"""handlers/on_message.py and handlers/on_edit.py - driven with fake Telethon events; the database layer is replaced by a recorder."""

import asyncio
import logging
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError
from telethon import types, utils
from telethon.tl.types import (
    MessageActionChannelMigrateFrom,
    MessageActionChatMigrateTo,
    MessageActionPhoneCall,
    PeerChannel,
    PeerChat,
    PhoneCallDiscardReasonMissed,
)

from handlers import ingest_filter, on_edit, on_message
from utils.text_matching import fold

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _bare(cls, **attrs):
    obj = cls.__new__(cls)
    for key, value in attrs.items():
        setattr(obj, key, value)
    return obj


class FakeClient:
    """Captures the handler a module registers, keyed by Telethon event class name."""

    def __init__(self):
        self.handlers = {}

    def on(self, event_builder):
        def decorator(fn):
            self.handlers[event_builder.__name__] = fn
            return fn

        return decorator


PHOTO = types.MessageMediaPhoto(photo=types.Photo(id=1, access_hash=1, file_reference=b"", date=None, sizes=[], dc_id=1))
VIDEO_ATTRIBUTE = types.DocumentAttributeVideo(duration=1, w=1, h=1)
ANIMATED_ATTRIBUTE = types.DocumentAttributeAnimated()
STICKER_ATTRIBUTE = types.DocumentAttributeSticker(alt="x", stickerset=types.InputStickerSetEmpty())


def file_media(*attributes, size=1000):
    """A real Telethon file attachment (not a look-alike), so handlers/media_filter.py classifies it as it would a live one."""
    document = types.Document(
        id=1, access_hash=1, file_reference=b"", date=None, mime_type="application/octet-stream", size=size, dc_id=1, attributes=list(attributes)
    )
    return types.MessageMediaDocument(document=document)


class FakeEvent:
    def __init__(
        self, *, chat_id: int | None = 123, sender_id: int | None = 55, text="hello", action=None, message_id=9, edit_date=None, ttl_period=None, media=None
    ):
        self.chat_id = chat_id
        self.sender_id = sender_id
        self.message = SimpleNamespace(
            id=message_id, message=text, text=text, action=action, date=NOW, edit_date=edit_date, ttl_period=ttl_period, media=media
        )

    async def get_chat(self):
        return _bare(types.User, first_name="Bob", username=None)

    async def get_sender(self):
        return _bare(types.User, username="bob", first_name="Bob", last_name="B")


def run(coro):
    return asyncio.run(coro)


class _SpyMessage:
    """Wraps a fake message and records every read of its CONTENT (`.message` / `.text`); ids, dates and the service `action` are not content."""

    def __init__(self, base, touched):
        self._base, self._touched = base, touched
        self.id, self.date, self.action, self.edit_date = base.id, base.date, base.action, base.edit_date
        self.ttl_period, self.media = base.ttl_period, base.media  # metadata, not content

    @property
    def message(self):
        self._touched.append("message")
        return self._base.message

    @property
    def text(self):
        self._touched.append("text")
        return self._base.text


class SpyEvent(FakeEvent):
    """A FakeEvent that records every sign of a handler reading content or asking Telegram about the chat/sender."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.touched: list[str] = []
        self.message = _SpyMessage(self.message, self.touched)

    async def get_chat(self):
        self.touched.append("get_chat")
        return await super().get_chat()

    async def get_sender(self):
        self.touched.append("get_sender")
        return await super().get_sender()


@pytest.fixture(autouse=True)
def blocked_chats(monkeypatch):
    """
    The set of chat ids the blocklist reports as blocked - empty by default, so every pre-existing test below runs as if the feature did not exist.
    Replaces only the database half (ingest_filter._lookup); the real should_skip() and the handlers' own wiring stay under test.
    """
    blocked: set[int] = set()
    monkeypatch.setattr(ingest_filter, "_lookup", lambda chat_id: chat_id in blocked)
    return blocked


@pytest.fixture(autouse=True)
def ignore_rules(monkeypatch):
    """
    The folded ignore-rule phrases per chat id ({chat_id: [phrase, ...]}) - empty by default,
    so every test that is not about ignore rules runs as if the feature did not exist.
    Replaces only the database half (ingest_filter._load_patterns); the real should_ignore_text(), the matching and the handlers' wiring stay under test.
    """
    rules: dict[int, list[str]] = {}
    monkeypatch.setattr(ingest_filter, "_load_patterns", lambda chat_id: rules.get(chat_id, []))
    return rules


@pytest.fixture
def new_message_handler():
    client = FakeClient()
    on_message.register(client)
    return client.handlers["NewMessage"]


@pytest.fixture
def edited_handler():
    client = FakeClient()
    on_edit.register(client)
    return client.handlers["MessageEdited"]


@pytest.fixture
def recorded(monkeypatch):
    calls = {"persist": [], "migration": [], "edit": []}
    monkeypatch.setattr(on_message, "_persist_message", lambda *a: calls["persist"].append(a))
    monkeypatch.setattr(on_message, "_record_migration", lambda old, new: calls["migration"].append((old, new)))
    monkeypatch.setattr(on_edit, "_persist_edit", lambda *a: calls["edit"].append(a))
    return calls


class TestNewMessageHandler:
    def test_text_message_is_persisted_with_resolved_fields(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(text="hello world")))
        assert len(recorded["persist"]) == 1
        (chat_id, chat_name, chat_type, chat_username, sender_id, username, first, last, msg_id, text, date, kind, size, tg_file_id, service) = recorded["persist"][0]
        assert (chat_id, chat_name, chat_type, sender_id, msg_id, text) == (123, "Bob", "private", 55, 9, "hello world")
        assert username == "bob" and date == NOW
        assert (kind, size, tg_file_id, service) == (None, None, None, False)

    def test_a_message_with_nothing_to_store_is_skipped(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(text="")))
        assert recorded["persist"] == []

    def test_a_media_only_photo_is_archived_without_text(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(text="", media=PHOTO)))
        assert len(recorded["persist"]) == 1
        args = recorded["persist"][0]
        assert args[9] is None and args[11:13] == ("photo", None)

    def test_a_media_only_file_carries_its_declared_size(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(text="", media=file_media(VIDEO_ATTRIBUTE, size=4096))))
        assert recorded["persist"][0][11:13] == ("video", 4096)

    def test_a_caption_is_kept_next_to_the_media_kind(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(text="look", media=PHOTO)))
        args = recorded["persist"][0]
        assert args[9] == "look" and args[11] == "photo"

    @pytest.mark.parametrize("attributes", [(VIDEO_ATTRIBUTE, ANIMATED_ATTRIBUTE), (STICKER_ATTRIBUTE,)])
    def test_a_gif_or_sticker_alone_is_still_skipped(self, new_message_handler, recorded, attributes):
        run(new_message_handler(FakeEvent(text="", media=file_media(*attributes))))
        assert recorded["persist"] == []

    def test_missed_call_is_archived_as_a_labelled_message(self, new_message_handler, recorded):
        action = MessageActionPhoneCall(call_id=1, reason=PhoneCallDiscardReasonMissed())
        run(new_message_handler(FakeEvent(text="", action=action)))
        assert recorded["persist"][0][9] == "[Missed call]"
        # The label is TeleVault's own: the Text switch must never withhold it.
        assert recorded["persist"][0][14] is True

    def test_the_telegram_file_id_is_passed_on_for_edit_tracking(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(text="", media=PHOTO)))
        assert recorded["persist"][0][13] == 1  # PHOTO's id

    def test_event_without_chat_id_is_skipped_with_a_warning(self, new_message_handler, recorded, caplog):
        with caplog.at_level(logging.WARNING, logger="handlers.on_message"):
            run(new_message_handler(FakeEvent(chat_id=None)))
        assert recorded["persist"] == []
        assert "no chat_id" in caplog.text

    def test_missing_chat_id_is_checked_before_migration_handling(self, new_message_handler, recorded):
        """Regression: the guard used to sit AFTER the migration branches, which then received chat_id=None."""
        action = MessageActionChatMigrateTo(channel_id=555)
        run(new_message_handler(FakeEvent(chat_id=None, text="", action=action)))
        assert recorded["migration"] == []

    def test_group_upgraded_to_supergroup_is_recorded_from_the_old_chat(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(chat_id=-777, text="", action=MessageActionChatMigrateTo(channel_id=555))))
        assert recorded["migration"] == [(-777, utils.get_peer_id(PeerChannel(555)))]
        assert recorded["persist"] == []

    def test_migration_seen_from_the_new_supergroup(self, new_message_handler, recorded):
        action = MessageActionChannelMigrateFrom(title="x", chat_id=777)
        run(new_message_handler(FakeEvent(chat_id=-1000000000555, text="", action=action)))
        assert recorded["migration"] == [(utils.get_peer_id(PeerChat(777)), -1000000000555)]

    def test_database_outage_is_logged_briefly_and_never_crashes_the_listener(self, new_message_handler, monkeypatch, caplog):
        def boom(*args):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

        monkeypatch.setattr(on_message, "_persist_message", boom)
        with caplog.at_level(logging.ERROR, logger="handlers.on_message"):
            run(new_message_handler(FakeEvent()))
        assert "database unreachable" in caplog.text
        assert "Traceback" not in caplog.text

    def test_unexpected_error_is_logged_and_swallowed(self, new_message_handler, monkeypatch, caplog):
        def boom(*args):
            raise ValueError("bad row")

        monkeypatch.setattr(on_message, "_persist_message", boom)
        with caplog.at_level(logging.ERROR, logger="handlers.on_message"):
            run(new_message_handler(FakeEvent()))
        assert "Failed to archive message" in caplog.text


class TestEditedHandler:
    def test_edit_is_persisted(self, edited_handler, recorded):
        run(edited_handler(FakeEvent(text="edited text", edit_date=NOW)))
        assert len(recorded["edit"]) == 1
        args = recorded["edit"][0]
        assert args[0] == 123 and args[4] == 55 and args[9] == "edited text"
        assert args[12:] == (None, None, None)

    def test_event_without_chat_id_is_skipped_with_a_warning(self, edited_handler, recorded, caplog):
        with caplog.at_level(logging.WARNING, logger="handlers.on_edit"):
            run(edited_handler(FakeEvent(chat_id=None)))
        assert recorded["edit"] == []
        assert "no chat_id" in caplog.text

    def test_event_without_sender_is_skipped(self, edited_handler, recorded):
        run(edited_handler(FakeEvent(sender_id=None)))
        assert recorded["edit"] == []

    def test_non_text_edit_is_skipped(self, edited_handler, recorded):
        run(edited_handler(FakeEvent(text="")))
        assert recorded["edit"] == []

    def test_an_edit_of_a_media_only_message_is_passed_on_without_text(self, edited_handler, recorded):
        run(edited_handler(FakeEvent(text="", media=PHOTO, edit_date=NOW)))
        args = recorded["edit"][0]
        assert args[9] is None and args[12:] == ("photo", None, 1)  # kind, size, Telegram file id (PHOTO.photo.id)

    def test_an_edit_of_a_sticker_is_still_skipped(self, edited_handler, recorded):
        run(edited_handler(FakeEvent(text="", media=file_media(STICKER_ATTRIBUTE))))
        assert recorded["edit"] == []

    def test_database_outage_never_crashes_the_listener(self, edited_handler, monkeypatch, caplog):
        def boom(*args):
            raise OperationalError("SELECT 1", {}, Exception("down"))

        monkeypatch.setattr(on_edit, "_persist_edit", boom)
        with caplog.at_level(logging.ERROR, logger="handlers.on_edit"):
            run(edited_handler(FakeEvent()))
        assert "database unreachable" in caplog.text


class TestIngestBlocklist:
    """A blocked chat is dropped BEFORE its content is read, before Telegram is asked about it, and before anything is written."""

    def test_a_blocked_chats_message_is_not_persisted_and_nothing_is_touched(self, new_message_handler, recorded, blocked_chats):
        blocked_chats.add(123)
        event = SpyEvent(chat_id=123, text="private words")
        run(new_message_handler(event))
        assert recorded["persist"] == []
        assert event.touched == []  # no content read, no get_chat(), no get_sender()

    def test_other_chats_are_still_archived(self, new_message_handler, recorded, blocked_chats):
        blocked_chats.add(999)
        run(new_message_handler(FakeEvent(chat_id=123)))
        assert len(recorded["persist"]) == 1

    def test_the_lookup_is_made_for_the_events_own_chat_id(self, new_message_handler, edited_handler, recorded, monkeypatch):
        seen = []
        monkeypatch.setattr(ingest_filter, "_lookup", lambda chat_id: seen.append(chat_id) or False)
        run(new_message_handler(FakeEvent(chat_id=123)))
        run(edited_handler(FakeEvent(chat_id=456, edit_date=NOW)))
        assert seen == [123, 456]

    def test_a_blocked_chats_edit_is_not_persisted_and_nothing_is_touched(self, edited_handler, recorded, blocked_chats):
        """The edit handler inserts a message it has never seen, so without this a blocked chat would keep leaking through edits."""
        blocked_chats.add(123)
        event = SpyEvent(chat_id=123, text="edited private words", edit_date=NOW)
        run(edited_handler(event))
        assert recorded["edit"] == []
        assert event.touched == []

    def test_other_chats_edits_are_still_recorded(self, edited_handler, recorded, blocked_chats):
        blocked_chats.add(999)
        run(edited_handler(FakeEvent(chat_id=123, edit_date=NOW)))
        assert len(recorded["edit"]) == 1

    def test_a_blocked_groups_upgrade_is_still_recorded(self, new_message_handler, recorded, blocked_chats):
        """The migration service message holds no text, and recording it is what carries the block over to the new id."""
        blocked_chats.add(-777)
        run(new_message_handler(FakeEvent(chat_id=-777, text="", action=MessageActionChatMigrateTo(channel_id=555))))
        assert recorded["migration"] == [(-777, utils.get_peer_id(PeerChannel(555)))]
        assert recorded["persist"] == []

    def test_unreadable_rules_skip_the_message_rather_than_archive_it(self, new_message_handler, recorded, monkeypatch, caplog):
        def broken(chat_id):
            raise ValueError("rules unreadable")

        monkeypatch.setattr(ingest_filter, "_lookup", broken)
        event = SpyEvent(chat_id=123)
        with caplog.at_level(logging.ERROR, logger="handlers.ingest_filter"):
            run(new_message_handler(event))
        assert recorded["persist"] == [] and event.touched == []
        assert "rather than risk archiving a blocked chat" in caplog.text

    def test_unreadable_rules_skip_the_edit_too(self, edited_handler, recorded, monkeypatch):
        def broken(chat_id):
            raise ValueError("rules unreadable")

        monkeypatch.setattr(ingest_filter, "_lookup", broken)
        run(edited_handler(FakeEvent(chat_id=123, edit_date=NOW)))
        assert recorded["edit"] == []

    def test_a_blocked_chat_is_logged_without_its_content(self, new_message_handler, recorded, blocked_chats, caplog):
        blocked_chats.add(123)
        with caplog.at_level(logging.DEBUG, logger="handlers.on_message"):
            run(new_message_handler(FakeEvent(chat_id=123, text="TOP SECRET WORDS", message_id=77)))
        assert "TOP SECRET WORDS" not in caplog.text
        assert "77" in caplog.text and "123" in caplog.text



class TestMessageIgnoreRules:
    """A message whose text matches a rule is dropped before anything is looked up or stored; only plain text is matched, never a caption."""

    ALERT = "🚨 М. ХАРКІВ - ОГОЛОШЕНА ПОВІТРЯНА ТРИВОГА"

    def test_a_matching_message_is_not_persisted_and_telegram_is_not_asked_about_it(self, new_message_handler, recorded, ignore_rules):
        ignore_rules[123] = [fold("оголошена повітряна тривога")]
        event = SpyEvent(chat_id=123, text=self.ALERT)
        run(new_message_handler(event))
        assert recorded["persist"] == []
        assert "get_chat" not in event.touched and "get_sender" not in event.touched

    def test_matching_ignores_case_and_the_emoji_around_the_phrase(self, new_message_handler, recorded, ignore_rules):
        ignore_rules[123] = [fold("Повітряна ТРИВОГА")]
        run(new_message_handler(FakeEvent(chat_id=123, text=self.ALERT)))
        assert recorded["persist"] == []

    def test_a_message_without_the_phrase_is_still_archived(self, new_message_handler, recorded, ignore_rules):
        ignore_rules[123] = [fold("повітряна тривога")]
        run(new_message_handler(FakeEvent(chat_id=123, text="Привіт, як справи?")))
        assert len(recorded["persist"]) == 1

    def test_a_rule_for_another_chat_does_not_apply_here(self, new_message_handler, recorded, ignore_rules):
        ignore_rules[999] = [fold("тривога")]
        run(new_message_handler(FakeEvent(chat_id=123, text="тривога")))
        assert len(recorded["persist"]) == 1

    def test_the_rules_are_loaded_for_the_events_own_chat(self, new_message_handler, edited_handler, recorded, monkeypatch):
        seen = []
        monkeypatch.setattr(ingest_filter, "_load_patterns", lambda chat_id: seen.append(chat_id) or [])
        run(new_message_handler(FakeEvent(chat_id=123)))
        run(edited_handler(FakeEvent(chat_id=456, edit_date=NOW)))
        assert seen == [123, 456]

    def test_a_caption_is_never_matched(self, new_message_handler, recorded, ignore_rules):
        """The owner's decision: text only. A photo whose caption contains the phrase is archived."""
        ignore_rules[123] = [fold("тривога")]
        event = FakeEvent(chat_id=123, text="тривога")
        event.message.media = types.MessageMediaPhoto()
        run(new_message_handler(event))
        assert len(recorded["persist"]) == 1

    def test_a_link_preview_is_not_a_file(self, new_message_handler, recorded, ignore_rules):
        ignore_rules[123] = [fold("тривога")]
        event = FakeEvent(chat_id=123, text="тривога https://example.com")
        event.message.media = types.MessageMediaWebPage(webpage=types.WebPageEmpty(id=1), force_large_media=False, force_small_media=False, manual=False, safe=True)
        run(new_message_handler(event))
        assert recorded["persist"] == []

    def test_a_call_label_is_never_matched(self, new_message_handler, recorded, ignore_rules):
        ignore_rules[123] = [fold("missed call")]
        action = MessageActionPhoneCall(call_id=1, video=False, reason=PhoneCallDiscardReasonMissed(), duration=None)
        run(new_message_handler(FakeEvent(chat_id=123, text="", action=action)))
        assert len(recorded["persist"]) == 1

    def test_an_edit_into_a_matching_text_is_dropped(self, edited_handler, recorded, ignore_rules):
        ignore_rules[123] = [fold("тривога")]
        event = SpyEvent(chat_id=123, text="Повітряна ТРИВОГА!", edit_date=NOW)
        run(edited_handler(event))
        assert recorded["edit"] == []
        assert "get_chat" not in event.touched

    def test_an_edit_that_does_not_match_is_still_recorded(self, edited_handler, recorded, ignore_rules):
        ignore_rules[123] = [fold("тривога")]
        run(edited_handler(FakeEvent(chat_id=123, text="all clear", edit_date=NOW)))
        assert len(recorded["edit"]) == 1

    def test_unreadable_rules_skip_the_message_rather_than_archive_it(self, new_message_handler, recorded, monkeypatch, caplog):
        def broken(chat_id):
            raise ValueError("rules unreadable")

        monkeypatch.setattr(ingest_filter, "_load_patterns", broken)
        with caplog.at_level(logging.ERROR, logger="handlers.ingest_filter"):
            run(new_message_handler(FakeEvent(chat_id=123, text="hello")))
        assert recorded["persist"] == []
        assert "rather than risk archiving a message you asked to ignore" in caplog.text

    def test_unreadable_rules_skip_the_edit_too(self, edited_handler, recorded, monkeypatch):
        def broken(chat_id):
            raise ValueError("rules unreadable")

        monkeypatch.setattr(ingest_filter, "_load_patterns", broken)
        run(edited_handler(FakeEvent(chat_id=123, text="hello", edit_date=NOW)))
        assert recorded["edit"] == []

    def test_a_blocked_chat_never_reaches_the_rules(self, new_message_handler, recorded, blocked_chats, monkeypatch):
        """The blocklist decides first and without reading anything: the rules must not even be loaded for a blocked chat."""
        blocked_chats.add(123)
        monkeypatch.setattr(ingest_filter, "_load_patterns", lambda chat_id: pytest.fail("rules were loaded for a blocked chat"))
        run(new_message_handler(FakeEvent(chat_id=123)))
        assert recorded["persist"] == []

    def test_a_group_upgrade_is_recorded_whatever_the_rules_say(self, new_message_handler, recorded, ignore_rules):
        """Migration service messages carry no text and are handled before any filter - recording them is what carries a rule over to the new id."""
        ignore_rules[-777] = [fold("тривога")]
        run(new_message_handler(FakeEvent(chat_id=-777, text="", action=MessageActionChatMigrateTo(channel_id=555))))
        assert recorded["migration"] == [(-777, utils.get_peer_id(PeerChannel(555)))]

    def test_neither_the_phrase_nor_the_text_is_ever_logged(self, new_message_handler, edited_handler, recorded, ignore_rules, caplog):
        ignore_rules[123] = [fold("секретна фраза")]
        with caplog.at_level(logging.DEBUG):
            run(new_message_handler(FakeEvent(chat_id=123, text="Це СЕКРЕТНА ФРАЗА тут", message_id=77)))
            run(edited_handler(FakeEvent(chat_id=123, text="знову секретна фраза", message_id=78, edit_date=NOW)))
        assert "секретна" not in caplog.text.lower() and "СЕКРЕТНА" not in caplog.text
        assert "77" in caplog.text and "78" in caplog.text and "123" in caplog.text


class TestSelfDestructingMessages:
    """Telegram's API Terms: do not keep self-destructing content from disappearing.
    Such a message is never archived, nor are its edits."""

    def test_a_new_message_with_an_auto_delete_timer_is_not_archived(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(text="gone tomorrow", ttl_period=86400)))
        assert recorded["persist"] == []

    def test_a_view_once_photo_caption_is_not_archived(self, new_message_handler, recorded):
        run(new_message_handler(FakeEvent(text="look", media=types.MessageMediaPhoto(ttl_seconds=10))))
        assert recorded["persist"] == []

    def test_an_edit_of_a_self_destructing_message_is_not_stored_as_a_new_record(self, edited_handler, recorded):
        run(edited_handler(FakeEvent(text="edited", ttl_period=604800)))
        assert recorded["edit"] == []

    def test_the_decision_needs_neither_content_nor_telegram_nor_the_database(self, new_message_handler, edited_handler, recorded, monkeypatch):
        consulted = []  # recorded, not raised: should_skip() swallows errors and would hide an AssertionError

        def spy_lookup(chat_id):
            consulted.append(chat_id)
            return False

        def spy_patterns(chat_id):
            consulted.append(chat_id)
            return []

        monkeypatch.setattr(ingest_filter, "_lookup", spy_lookup)
        monkeypatch.setattr(ingest_filter, "_load_patterns", spy_patterns)
        for handler in (new_message_handler, edited_handler):
            event = SpyEvent(text="secret", ttl_period=60)
            run(handler(event))
            assert event.touched == []
        assert consulted == []

    def test_a_message_without_a_timer_is_still_archived(self, new_message_handler, edited_handler, recorded):
        run(new_message_handler(FakeEvent(text="stays", ttl_period=None)))
        run(edited_handler(FakeEvent(text="stays too", ttl_period=0)))
        assert len(recorded["persist"]) == 1 and len(recorded["edit"]) == 1