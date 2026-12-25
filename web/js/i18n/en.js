/**
 * English (en) translation strings.
 *
 * Keys are namespaced by area (nav.*, health.*, common.*) so this stays organized as views are added in later steps.
 * Add new keys here AND in uk.js together - TeleVaultI18n's t() falls back to the key itself if a translation is missing,
 * so a mismatch won't crash the UI, but it will silently show English/raw keys in the Ukrainian UI.
 * Keep both files in sync as a habit, not just when convenient.
 */

export const en = {
  "app.wordmark": "TeleVault",
  "app.adminBadge": "Admin",

  "nav.chats": "Chats",
  "nav.stats": "Stats",
  "nav.settings": "Settings",
  "nav.admin": "Admin",
  "nav.ariaLabel": "Main navigation",
  "nav.collapse": "Collapse the sidebar",
  "nav.expand": "Expand the sidebar",

  "common.comingSoon": "This view isn't built yet.",
  "common.loading": "Loading…",
  "common.error": "Something went wrong.",
  "common.clearSearch": "Clear search",
  "common.createArchive": "Create archive database",
  "common.pageOf": "Page {page} of {pages}",
  "common.pageOfPrefix": "Page",
  "common.pageOfSuffix": "of",
  "common.jumpToPage": "Jump to page",
  "common.first": "First",
  "common.last": "Last",
  "common.prev": "Previous",
  "common.next": "Next",
  "common.type.private": "Private",
  "common.type.group": "Group",
  "common.type.supergroup": "Supergroup",
  "common.type.channel": "Channel",

  "chats.empty": "No chats archived yet.",
  "chats.noPreview": "No messages yet",
  "chats.mediaPreview": "Media",

  "messages.empty": "No messages found.",
  "messages.noText": "(no text)",
  "messages.media.photo": "Photo",
  "messages.media.video": "Video",
  "messages.media.voice": "Voice message",
  "messages.media.audio": "Audio",
  "messages.media.document": "File",
  "media.show.photo": "Show photo",
  "media.play.video": "Play video",
  "media.play.voice": "Play voice message",
  "media.play.audio": "Play audio",
  "media.open": "Open",
  "media.save": "Save",
  "media.close": "Close",
  "media.zoom": "Enlarge photo",
  "media.why.label": "Which files can be opened here?",
  "media.why.text":
    "TeleVault only opens PDF and plain-text files (.txt, .md, .csv, .log) in the browser. Other files, such as .xlsx, .docx, .zip or .html, can only be saved: a file archived from a chat could hide a script. Save it and open it on your device.",
  "media.loading": "Loading...",
  "media.loadFailed": "Could not load the file. Press the button to try again.",
  "media.status.pending": "waiting to be saved",
  "media.status.skipped": "not saved (switched off or stopped in Settings)",
  "media.status.too_large": "too large to save",
  "media.status.disk_full": "not saved: the storage limit was reached",
  "media.status.unavailable": "no longer available on Telegram",
  "media.status.failed": "saving failed",
  "media.status.replaced": "replaced before it was saved",
  "media.status.removed": "removed by the administrator to free disk space",
  "media.unit.B": "B",
  "media.unit.KB": "KB",
  "media.unit.MB": "MB",
  "media.unit.GB": "GB",
  "settings.filesUsage": "Storage used: {used} of {limit}",
  "settings.filesStored": "{n} files saved.",
  "settings.filesWaiting": "{n} waiting to be saved.",
  "settings.filesRefused":
    "{n} could not be saved (too large, storage full or failed). The size limit for one file is {max}.",
  "settings.filesRemoved":
    "{n} removed by the administrator to free disk space. The messages are kept.",
  "settings.filesRetry": "Try again",
  "settings.filesRetrying": "Queuing...",
  "settings.filesQueueTitle": "Storage and queue",
  "settings.devicesLogoutNote":
    "Ending the session of a device, or of all other devices, signs that device out of Telegram. It does not sign anyone out of TeleVault: your TeleVault login is separate and stays as it is.",
  "settings.filesDismiss": "Dismiss",
  "settings.filesDismissed": "{n} files were dismissed.",
  "settings.filesDismissHelp":
    'Dismiss hides the "could not be saved" note. Nothing is deleted, and "Try again" still queues these files.',
  "settings.filesShowDismissed": "Show dismissed ({n})",
  "settings.filesShowDismissedHelp":
    "See which files were dismissed, and skip single files for good.",
  "settings.dismissedTitle": "Dismissed files",
  "settings.dismissedIntro":
    'These files could not be saved and were dismissed. "Try again" puts every file in this list back in the download queue, so after freeing space or raising a limit you only need to skip the ones you do not want. "Skip for good" means "Try again" will never queue that file. There is no undo button. To get such a file back, delete that chat\'s stored data and backfill it again.',
  "settings.dismissedSkip": "Skip for good",
  "settings.dismissedGoTo": "Go to",
  "settings.dismissedSkipped": "Skipped for good",
  "settings.dismissedNone": "No dismissed files.",
  "settings.dismissedShowing": "Showing {shown} of {total} files.",
  "settings.dismissedConfirm":
    'Skip this file for good? "Try again" will never download it. To get it back later, delete the chat\'s stored data and backfill the chat again.',
  "dialog.close": "Close",
  "settings.filesRetried": "{n} files were put back in the queue.",
  "settings.filesRetryHelp":
    "Files that are still over a limit are refused again.",
  "messages.searchPlaceholder": "Search message text…",

  "deleted.empty": "No deleted messages found.",
  "deleted.searchPlaceholder": "Search deleted message text…",
  "deleted.noRecord": "No deletion record found.",
  "deleted.actor.channel_admin": "Deleted by a channel admin",
  "deleted.actor.self": "Deleted by you",
  "deleted.actor.unknown": "Deleted by - unknown",
  "deleted.confidence.channel_admin":
    "Only a channel admin can delete a channel post - regular subscribers cannot delete posts.",
  "deleted.confidence.self":
    "Saved Messages is only accessible to you - no one else can see it, let alone delete from it.",

  "stats.totalMessages": "Total messages",
  "stats.totalDeleted": "Deleted",
  "stats.totalEdited": "Edited",
  "stats.totalChats": "Chats",
  "stats.totalSenders": "Senders",
  "stats.archivingSince": "Archiving since",
  "stats.perChatTitle": "Per-chat breakdown",
  "stats.empty": "No chat data yet.",
  "stats.tableChat": "Chat",
  "stats.tableMessages": "Messages",
  "stats.tableDeleted": "Deleted",
  "stats.tableEdited": "Edited",
  "stats.tableLastSeen": "Last message",

  "health.statusOk": "OK",
  "health.statusDegraded": "Degraded",
  "health.dbReadable": "Database readable",
  "health.dbNotSetUp": "Archive database not set up yet",
  "health.no": "No",
  "health.yes": "Yes",
  "health.sessionExists": "Telegram session found",
  "health.sessionExistsNote":
    "“Found” means TeleVault holds a saved login. If that session is ended in Telegram, TeleVault only notices when the archiver next tries to connect (when you press Start).",
  "health.sessionEnded": "Telegram session ended",
  "health.sessionEndedHelp":
    "Telegram no longer accepts TeleVault's saved session, so nothing new is being archived.",
  "health.relink": "Link Telegram again",
  "health.messageCount": "Archived messages",
  "health.unattached": "Your archive database hasn't been created yet.",
  "health.unavailable":
    "Your archive database is currently unavailable. Try again shortly, or contact your administrator.",
  "health.misconfigured":
    "Your archive database reference is misconfigured and cannot be fixed by retrying. Contact your administrator immediately.",
  "health.refresh": "Refresh",

  "theme.toggleLabel": "Toggle theme",
  "lang.selectLabel": "Language",
  "lang.toggleLabel": "Change language",

  // Backfill additions
  "nav.backfill": "Backfill",

  "backfill.aboutTitle": "About backfill",
  "backfill.aboutIntro":
    "The live archiver only records messages sent while it's running. Backfill fills in the gap: it walks each chat's existing history on Telegram and archives everything TeleVault hasn't seen yet - useful right after your first setup, or for any chat TeleVault only recently joined.",
  "backfill.disclaimerSession":
    "Backfill needs its own Telegram connection. The live archiver must be stopped first - Telegram only allows one active session at a time.",
  "backfill.disclaimerDeleted":
    "Messages already deleted before a chat was first archived can never be recovered - Telegram's history API only returns what currently exists.",
  "backfill.disclaimerEdits":
    "Backfilled messages are stored as their current text only. Earlier edited versions from before archiving started cannot be recovered.",
  "backfill.disclaimerTimer":
    "Messages that Telegram sets to disappear on their own (auto-delete timers, view-once media) are never archived.",
  "backfill.floodWait":
    "Telegram asked to slow down - waiting {seconds} s. The run continues by itself.",
  "backfill.disclaimerApprox":
    "Progress and time remaining are estimates based on Telegram's message counts - treat them as a rough guide, not an exact figure.",
  "backfill.disclaimerBackground":
    "Once started, backfill keeps running on the server even if you close this tab or browser.",
  "backfill.mediaWarning":
    "Photos, videos, voice messages and files are downloaded too, for the messages this import finds. That takes a long time and a lot of disk space: one chat with a vast history can use up all the space TeleVault may take (the per-account limit set by the server administrator), and files over the per-file size limit are skipped. Choose the chats, and whether to also record the files of already archived messages, with that in mind. The files are downloaded slowly, one at a time, by the live archiver after the import, so the disk fills over hours or days, not at once.",
  "backfill.checkingConnection": "Checking live connection…",
  "backfill.connectionOn": "Live archiver is currently connected",
  "backfill.connectionOff": "Live archiver is not connected",
  "backfill.blockedNote": "- backfill is unavailable while it’s running.",
  "backfill.startButton": "Start backfill",
  "backfill.confirmTitle": "Start a backfill?",
  "backfill.confirmBody":
    "This will archive historical messages for the selected chat(s). It can take a long time for large histories.",
  "backfill.warningConnectionOn":
    "The live archiver looks like it's still connected. Stop it before starting a backfill.",
  "backfill.chatLabel": "Chat",
  "backfill.chatAll": "All chats (except blocked ones)",
  "backfill.chatGroupPrivate": "Private chats",
  "backfill.chatGroupGroups": "Groups",
  "backfill.chatGroupChannels": "Channels",
  "backfill.chatHint":
    'Tick one or more chats, or leave "All chats" ticked. Your own names are shown for people you labelled. Blocked chats are not listed. A chat you joined in the last few hours may not be listed yet - "All chats" includes it.',
  "backfill.chatHintUnavailable":
    'The list of your chats appears a minute or so after the live archiver starts, and only for an archiver that has run since this update. Until then only "All chats" can be chosen.',
  "backfill.chatSelected": "Selected: {n}",
  "backfill.chatFilter": "Search chats…",
  "backfill.finishedQuick":
    "The backfill has finished - it was too quick for a progress bar. The new run is the first line of the history below.",
  "backfill.finishedQuickError":
    "The backfill ended with an error before a progress bar could be shown. See the history below and the log.",
  "backfill.limitLabel": "Message limit per chat (optional)",
  "backfill.limitPlaceholder": "e.g. 500",
  "backfill.confirmStart": "Start",
  "backfill.modeLabel": "What to fetch",
  "backfill.modeAll": "Messages and files",
  "backfill.modeText": "Text only",
  "backfill.modeMedia": "Files only",
  "backfill.modeHint":
    '"Text only" saves the messages but no files. "Files only" fetches just the messages that carry a file. Which file types are saved at all is set under Settings -> Files. Choosing "Messages and files" for the first time after this update also looks through your older history once, so it takes longer and asks Telegram for more.',
  "backfill.cooldownWait":
    "A backfill finished recently. To go easy on Telegram, the next one can start in {time}.",
  "backfill.stateRunning": "Running",
  "backfill.stateCompleted": "Completed",
  "backfill.stateCancelled": "Cancelled",
  "backfill.stateError": "Error",
  "backfill.chats": "chats",
  "backfill.checked": "Messages checked: {checked} · saved: {stored}",
  "backfill.eta": "Est. remaining",
  "backfill.cancel": "Cancel",
  "backfill.historyTitle": "Run history",
  "backfill.noHistory": "No backfill runs yet.",
  "backfill.historyStarted": "Started",
  "backfill.historyStatus": "Status",
  "backfill.historyChats": "New chats",
  "backfill.historyStored": "Stored",
  "backfill.historySkipped": "Skipped",
  "backfill.historyDuration": "Duration",
  "backfill.unitHour": "h",
  "backfill.unitMinute": "m",
  "backfill.unitSecond": "s",

  "common.cancel": "Cancel",

  "archiver.running": "Archiver running",
  "archiver.stopped": "Archiver stopped",
  "archiver.starting": "Starting…",
  "archiver.stopping": "Stopping…",
  "archiver.startAction": "Start",
  "archiver.stopAction": "Stop",
  "archiver.confirmStop":
    "Stop the archiver? Real-time archiving will pause until you start it again.",

  "error.alreadyRunning": "It's already running.",
  "error.notRunning": "It isn't running right now.",
  "error.archiverConnected":
    "The live archiver is currently connected. Stop it first - a backfill and the live archiver can't use the same Telegram session at the same time.",
  "error.backfillRunning":
    "A backfill is currently running. Stop it first - it and the live archiver can't use the same Telegram session at the same time.",
  "error.backfillCooldown":
    "A backfill finished recently. To go easy on Telegram, only one backfill is allowed per cooldown period - try again later.",
  "error.archiveUnattached": "Your archive database hasn't been created yet.",
  "error.archiveUnavailable":
    "Your archive database is currently unavailable. Try again shortly, or contact your administrator.",
  "error.archiveMisconfigured":
    "Your archive database reference is misconfigured and cannot be fixed by retrying. Contact your administrator immediately.",
  "error.telegramNotLinked":
    "Link your Telegram account first (Settings → Telegram setup).",
  "error.telegramSessionEnded":
    "Telegram ended TeleVault's session. Link your Telegram account again (Settings → Telegram setup).",
  "error.notAdmin": "This action requires admin privileges.",
  "error.dbUnavailable":
    "The database is currently unavailable. Try again shortly, or contact your administrator.",

  // Auth additions
  "nav.logout": "Log out",

  "login.subtitle": "Sign in to your archive",
  "login.usernameLabel": "Username",
  "login.passwordLabel": "Password",
  "login.submit": "Sign in",
  "login.loggingIn": "Signing in…",
  "login.error": "Something went wrong. Please try again.",
  "login.registerPrompt": "Have an invite?",
  "login.registerLink": "Create an account",

  "register.subtitle": "Create your account",
  "register.inviteLabel": "Invite token",
  "register.usernameLabel": "Username",
  "register.usernameHint": "3-32 characters: letters, digits, . _ -",
  "register.passwordLabel": "Password",
  "register.confirmLabel": "Confirm password",
  "register.submit": "Create account",
  "register.creating": "Creating account…",
  "register.error": "Something went wrong. Please try again.",
  "register.passwordMismatch": "Passwords don't match.",
  "register.loginPrompt": "Already have an account?",
  "register.loginLink": "Sign in",

  // Settings tab (web/js/views/settings.js) - lean by design, just links out to the dedicated Telegram/archive setup page below.
  // See that page's own keys (tgSetup.*) for everything else - this used to all live under settings.*,
  // moved out once Settings became its own page-with-a-link rather than the thing housing the wizard directly (see CHANGELOG for the reasoning).
  // Settings hub (tiles + pop-up) - see SHEETS / SETTINGS_GROUPS in views/settings.js.
  "settings.groupTelegram": "Telegram",
  "settings.groupArchived": "What is archived",
  "settings.groupStorage": "Storage & cleanup",
  "settings.sheetClose": "Close",
  "settings.tileLinked": "Linked",
  "settings.linkedNote":
    "“Linked” means TeleVault holds a saved Telegram login. If it was ended in Telegram, TeleVault only notices when the archiver next tries to connect (Start).",
  "settings.tileNotLinked": "Not linked yet",
  "settings.tileDevices": "Review and end sessions",
  "settings.tileNone": "None yet",
  "settings.tileBlocklist": "{n} not archived",
  "settings.tileIgnore": "{n} active",
  "settings.tileFiles": "{n} of {total} types saved",
  "settings.tileData": "Permanent - read first",
  // Auto-read (views/settings.js, api/routes/auto_read.py): the one setting that acts on the real Telegram account.
  "settings.autoReadTitle": "Auto-read",
  "settings.tileAutoRead": "{n} chats",
  "settings.tileAutoReadOff": "Off",
  "settings.autoReadWarningTitle": "This acts on your real Telegram account",
  "settings.autoReadWarning":
    "Archiving only listens to your account. This feature automatically sends actions to Telegram as you, in the background, from your own account. Whatever it does counts as done by you, and all consequences are your responsibility. A chat that has been marked as read stays read; turning the feature off does not undo it.",
  "settings.autoReadWhat":
    "What it does: for every chat you choose below, TeleVault marks the chat as read up to its newest message. It checks about once a minute and also when a new message arrives, and reads each chat at most about once a minute (a read can therefore come a minute or two after a message). It is the same as opening the chat yourself and reading all the unread messages: the unread badge disappears on all your devices and the read marker moves to the end of the chat. Messages that mention you and reactions to your messages stay unread. It works only while the archiver is running, and also for chats you chose not to archive.",
  "settings.autoReadWhyNot":
    "Why some chats are missing: only channels, groups and supergroups can be chosen. Private chats and bots are left out on purpose, because there a read tells the other person that you have seen their message, and you did not choose to send that. Secret chats cannot be reached at all. Reads are spaced out and at most {max} chats can be chosen, so that your account does not run into Telegram's limits against abuse.",
  "settings.autoReadAccept":
    "I understand that this acts on my real Telegram account and I accept all the consequences.",
  "settings.autoReadAgreed": "You accepted these terms on {date}.",
  "settings.autoReadChats": "Chats to read automatically",
  "settings.autoReadSelected": "Selected: {n} of {max}",
  "settings.autoReadLockHint": "Tick the box above to choose chats.",
  "settings.autoReadNoList":
    "Your chat list is not available yet. It appears shortly after the archiver starts: start the archiver, then open this window again.",
  "settings.autoReadNoChats":
    "No channels or groups were found in your chat list.",
  "settings.autoReadCancel": "Cancel",
  "settings.autoReadSave": "Save",
  "settings.autoReadSaving": "Saving…",
  "settings.autoReadSaved": "Saved.",
  "error.autoReadTermsRequired": "Accept the terms before choosing chats.",
  "error.autoReadChatListUnavailable":
    "Your chat list is not available yet. Start the archiver and try again in a moment.",
  "error.autoReadChatNotAllowed":
    "Only channels and groups from your own chat list can be read automatically. Reload the window and try again.",
  "settings.telegramCardTitle": "Telegram connection & archive",
  "settings.telegramCardLink": "Open Telegram setup",
  "settings.blocklistTitle": "Chats not archived",
  "settings.blocklistIntro":
    "Messages and edits in a chat on this list are no longer archived. Every other chat is - including any new chat - until you add it here. Messages already archived stay as they are. It takes effect with the next message, no restart needed. Anything that arrives while a chat is blocked is never stored, so it can't be recovered if you unblock the chat later.",
  "settings.blocklistChatLabel":
    "Chats to stop archiving (tick one or several)",
  "settings.blocklistSelected": "{n} selected",
  "settings.blocklistAdd": "Do not archive",
  "settings.blocklistAdding": "Blocking…",
  "settings.blocklistBlockedMany": "{n} chats blocked.",
  "settings.blocklistRemove": "Archive again",
  "settings.blocklistRemoving": "Unblocking…",
  "settings.blocklistEmpty":
    "No chat is blocked - every chat is being archived.",
  "settings.blocklistNoChats":
    "No chats to choose from yet. Your Telegram chats appear here once Telegram is linked.",
  "settings.blocklistShowAll": "Show all blocked chats ({n})",
  "settings.blocklistHide": "Hide blocked chats",
  "settings.blocklistBlocked": "Chat blocked.",
  "settings.blocklistUnblocked": "Chat is archived again.",
  "settings.blocklistUnnamed": "Unnamed chat",
  "settings.blocklistBlockedOn": "Blocked",
  "settings.ignoreTitle": "Ignore rules",
  "settings.ignoreIntro":
    'A message whose text contains one of these phrases is not archived. The phrase can be anywhere in the text and capital letters do not matter, but everything else does: word endings, spelling and spaces ("microsoft" and "rnicrosoft" are different phrases). Only the text of a message is checked, so a photo or file with a caption is still archived. A rule affects only new messages and edits: what is already archived stays, and what is ignored is never stored, so it can\'t be recovered later. It takes effect with the next message, no restart needed.',
  "settings.ignoreShowAll": "Show all rules ({n})",
  "settings.ignoreHide": "Hide rules",
  "settings.ignoreAdded": "Rule added.",
  "settings.ignoreRemoved": "Rule removed.",
  "settings.ignoreEditsLabel": "How rules affect edits",
  "settings.ignoreEditsDropped":
    "If the new text of an edited message matches a rule, the edit is dropped: the archive keeps the last version it already had, and the edit is not added to the message's history.",
  "settings.ignoreEditsRevived":
    "If a message was ignored and is later edited so that it no longer matches, it is archived from then on, as a new message marked as edited. Its earlier text was never stored, so its history starts with that edit.",
  "settings.ignorePatternLabel": "Phrase to ignore",
  "settings.ignorePatternPlaceholder": "e.g. That's what she said",
  "settings.ignoreScopeLegend": "Where to apply it",
  "settings.ignoreScopeAllChats": "All chats",
  "settings.ignoreScopeSelected": "Only these chats",
  "settings.ignoreFilterPlaceholder": "Search chats…",
  "settings.ignoreNoChats":
    "No chats to choose from yet (your Telegram chats appear once Telegram is linked), so a rule can only apply to all chats.",
  "settings.ignoreAdd": "Add rule",
  "settings.ignoreAdding": "Adding…",
  "settings.ignoreRemove": "Remove",
  "settings.ignoreRemoving": "Removing…",
  "settings.ignoreEmpty": "No rules yet - no message is being ignored.",
  "settings.ignoreScopeAll": "All chats",
  "settings.ignoreScopeChats": "Chats",
  "settings.ignoreMore": "and {n} more",
  "settings.ignoreAddedOn": "Added",
  "settings.retentionTitle": "Automatic cleanup",
  "settings.retentionIntro":
    "Delete archived messages that were sent more than a chosen number of months ago, once a day. Off until you turn it on. Deleting cannot be undone, so you always see how many messages would go first. It runs only while the archiver is running. Your chats, the list of chats not archived, ignore rules and your own names for people are never touched.",
  "settings.retentionOff": "Automatic cleanup is off.",
  "settings.retentionOn":
    "On: messages sent more than {months} months ago are deleted.",
  "settings.retentionNeverRan":
    "It has not run yet (it runs while the archiver is running).",
  "settings.retentionLastRun": "Last run: {when}, messages deleted: {n}.",
  "settings.retentionBlocked":
    "Stopped on {when}: it would have deleted far more messages than expected, so nothing was deleted. Check the preview below and save again to continue.",
  "settings.retentionFailed":
    "The last run ({when}) failed; it will be tried again later.",
  "settings.retentionMonthsLabel": "Delete messages older than (months)",
  "settings.retentionKeepDeleted":
    "Keep messages that were deleted in Telegram when cleaning up",
  "settings.retentionPreview": "Preview",
  "settings.retentionPreviewing": "Counting…",
  "settings.retentionNothing": "Nothing would be deleted right now.",
  "settings.retentionWould":
    "{count} of {total} stored messages would be deleted (sent between {from} and {to}). This cannot be undone.",
  "settings.retentionTurnOn": "Turn on",
  "settings.retentionSave": "Save changes",
  "settings.retentionSaving": "Saving…",
  "settings.retentionTurnOff": "Turn off",
  "settings.retentionTurningOff": "Turning off…",
  "settings.retentionConfirm":
    "Turn on automatic cleanup? About {count} messages sent more than {months} months ago will be permanently deleted, and older ones every day after that. There is no undo.",
  "settings.retentionSaved":
    "Saved. Cleanup starts within a minute while the archiver is running.",
  "settings.retentionTurnedOff":
    "Turned off. Nothing more will be deleted automatically.",
  "settings.retentionOutdated":
    "The archive changed: now {actual} messages would be deleted, more than you confirmed. Preview again.",
  "settings.groupNotifications": "Notifications",
  "settings.pushTitle": "Notifications on this device",
  "settings.tilePushOn": "On for this device",
  "settings.tilePushOff": "Off",
  "settings.pushIntro":
    "Get a notification on this device when an archived message is deleted. It tells you how many were deleted, never which chat or what they said.",
  "settings.pushDelay": "It usually arrives within a minute of the deletion.",
  "settings.pushPrivacy":
    "The notification travels through your browser's push service (Google, Mozilla or Apple). It is encrypted, so that service only sees that something was sent.",
  "settings.pushOn": "Notifications are on for this device.",
  "settings.pushOff": "Notifications are off for this device.",
  "settings.pushEnable": "Turn on",
  "settings.pushDisable": "Turn off",
  "settings.pushTest": "Send a test",
  "settings.pushTestSent": "Test sent. It should appear in a moment.",
  "settings.pushTestNotSent":
    "The push service did not accept the test. Try again in a minute.",
  "settings.pushDenied": "Permission was not given, so notifications stay off.",
  "settings.pushBlocked":
    "This browser is blocking notifications for TeleVault. Allow them in the browser's site settings, then come back.",
  "settings.pushInsecure":
    "Notifications need a secure page: open TeleVault over https (or at http://localhost).",
  "settings.pushIosInstall":
    "On iPhone and iPad, first add TeleVault to the Home Screen (Share, then Add to Home Screen) and open it from there. Needs iOS 16.4 or later.",
  "settings.pushUnsupported": "This browser does not support notifications.",
  "error.controlNotMigrated":
    "The server's account database needs updating first. Ask the administrator to run the control-database migration.",
  "error.pushEndpointNotAllowed":
    "This browser's push service is not supported.",
  "error.tooManyPushDevices":
    "Too many devices have notifications on. Turn one off first.",
  "error.pushDeviceUnknown":
    "This device is not registered. Turn notifications off and on again.",
  "error.pushTestTooSoon": "Wait a few seconds before the next test.",
  "error.pushKeyUnavailable":
    "The server cannot create its notification key. Tell the administrator.",
  "settings.filesTitle": "Files",
  "settings.filesIntro":
    'Which kinds of files are saved on this server\'s disk - for new messages and for every backfill. A kind you switch off is still noted in the chat ("Photo") but its file is not downloaded. Switching a kind back on also downloads the files that were held back. Files already saved are never deleted by this.',
  "settings.filesKind.photo": "Photos",
  "settings.filesKind.video": "Videos",
  "settings.filesKind.voice": "Voice messages",
  "settings.filesKind.audio": "Audio and music",
  "settings.filesKind.document": "Other files (documents)",
  "settings.filesKind.text": "Message text",
  "settings.filesTextOff":
    "Text is off: new messages are recorded without their words. Who wrote, when and in which chat is still saved, and so are file placeholders, edits and deletions - but a deleted message can then not be shown as text. This only affects new messages: text already saved stays, and text that was not saved cannot be brought back by switching this on again.",
  "settings.filesNoneAtAll":
    "Nothing is ticked: only who wrote, when and in which chat will be recorded.",
  "settings.filesNone":
    "Nothing is ticked: only the text of messages will be saved.",
  "settings.filesSave": "Save",
  "settings.filesSaving": "Saving…",
  "settings.filesSaved": "Saved.",
  "settings.filesSavedQueued":
    "{n} files that had been set aside (a switched-off type, a text-only backfill or Stop saving) will now be downloaded.",
  "settings.filesSavedSkipped":
    "{n} files that were waiting will not be downloaded.",
  "settings.filesArchiverOn":
    "Files are saved by the archiver, one at a time and slowly, and only while the archiver is running. It is running now.",
  "settings.filesArchiverOff":
    "The archiver is stopped, so no files are being saved. Start it with the button in the sidebar; files that are waiting are saved after it starts.",
  "settings.filesProgress":
    "Saving files in the background. This page updates by itself about every 30 seconds.",
  "settings.filesLoaderLabel": "Saving files",
  "settings.filesOrderNote":
    "Files are saved in one queue for all chats, in the order TeleVault first recorded their messages - not chat by chat and not by message date. With waiting files in several chats, older files of one chat can come after newer files of another.",
  "settings.filesDone": "Finished: no file is waiting any more.",
  "settings.filesDoneRefused":
    "Finished: no file is waiting any more, but some could not be saved (see above).",
  "settings.filesStop": "Stop saving",
  "settings.filesStopping": "Stopping…",
  "settings.filesStopHelp":
    "Takes the waiting files out of the queue. A file that is being downloaded right now still finishes. To queue them again, press Save above.",
  "settings.filesStopped":
    "{n} waiting files were taken out of the queue. Press Save above to queue them again.",
  "settings.dataTitle": "Delete all stored data",
  "settings.dataIntro":
    "Empties the archive: every stored message (with edit history and deleted-message copies), every chat and the people seen. Kept: the list of chats not archived, your own names for people, and which account this archive belongs to. Messages that arrive later are stored again as usual. This cannot be undone. It does not delete your TeleVault account.",
  "settings.dataClear": "Delete all stored data",
  "settings.dataClearing": "Deleting…",
  "settings.dataConfirmPhrase": "DELETE ALL",
  "settings.dataConfirm":
    "This permanently deletes every message, chat and edit history stored in your archive. There is no undo. Your settings and your own names for people stay.",
  "settings.dataCleared":
    "Done. Messages deleted: {messages}. Chats deleted: {chats}.",
  "settings.devicesTitle": "Telegram devices",
  "settings.devicesIntro":
    "Every device signed in to your Telegram account - the same list as Telegram's own Settings → Devices. Each time you link TeleVault a new entry is added, so old ones can pile up. Loading the list briefly connects to Telegram as TeleVault, so stop the archiver and any backfill first. The list is the truth about what Telegram still allows; the “Linked” status in TeleVault is only its own record and can be out of date until the archiver next connects.",
  "settings.devicesLoad": "Show my devices",
  "settings.devicesRefresh": "Refresh",
  "settings.devicesEmpty": "Telegram reported no devices.",
  "settings.deviceThisSession": "TeleVault (this session)",
  "settings.deviceSignedIn": "Signed in",
  "settings.deviceLastActive": "Last active",
  "settings.deviceEnd": "End session",
  "settings.deviceEnding": "Ending…",
  "settings.deviceUnnamed": "Unknown device",
  "settings.deviceEndConfirm":
    'End the session of "{device}"? It will be signed out of your Telegram account and has to log in again.',
  "settings.devicesEndOthers": "End all other devices",
  "settings.devicesEndOthersConfirm":
    "End every session except TeleVault's own? All your other devices (phones, computers, other apps) will be signed out of Telegram and must log in again.",

  // telegram-setup.html - the dedicated first-run page a new registration is sent to, also reachable any time from Settings above
  // (e.g. to relink a different account, or if an admin created the account by hand via manage_admin.py and it was never linked in the first place).
  "tgSetup.pageTitle": "Set up Telegram",
  "tgSetup.pageSubtitle":
    "Two quick steps: link the Telegram account to archive, then create the database it's stored in.",
  "tgSetup.telegramTitle": "Connect your Telegram account",
  "tgSetup.telegramStatusChecking": "Checking your Telegram link status…",
  "tgSetup.telegramIntro":
    "TeleVault archives messages using your own Telegram API credentials, not a shared app - this keeps your account's rate limits and access entirely separate from everyone else's.",
  "tgSetup.apiIdLabel": "API ID",
  "tgSetup.apiHashLabel": "API hash",
  "tgSetup.guideIntro":
    "You'll need an API ID and an API hash from Telegram itself. It only takes a couple of minutes:",
  // {siteLink} / {appsLink} are replaced in telegram-setup.js with real links that open in a new tab (same manual .replace() pattern as {phone} / {count} elsewhere).
  // Telegram's own page labels ("API development tools", "App title", "Short name", "Save changes") are deliberately left in English in every language -
  // they're what the user has to match on the page they're looking at.
  "tgSetup.guideStep1":
    "Open {siteLink} and log in with your Telegram phone number. Telegram will send you a confirmation code to enter there.",
  "tgSetup.guideStep2":
    "Once you're in, choose {appsLink}. Ignore the other options (log out, delete account).",
  "tgSetup.guideStep3":
    'Fill in "App title" and "Short name" - anything works, they\'re just labels for you. Leave the other fields as they are.',
  "tgSetup.guideStep4": 'Click "Save changes".',
  "tgSetup.guideStep5":
    "Copy the api_id and api_hash shown on that page into the fields below.",
  "tgSetup.credentialsStoredNote":
    "Stored encrypted; never shown again after saving.",
  "tgSetup.credentialsSubmit": "Save & continue",
  "tgSetup.savingCredentials": "Saving…",
  "tgSetup.phoneLabel": "Phone number",
  "tgSetup.phonePlaceholder": "+15551234567",
  "tgSetup.phoneHelp":
    "Including country code. Not stored anywhere - used only to request this one-time verification code.",
  "tgSetup.sendCodeSubmit": "Send code",
  "tgSetup.sendingCode": "Sending…",
  "tgSetup.useDifferentCredentials": "Use different credentials",
  "tgSetup.codeLabel": "Verification code",
  "tgSetup.codeHelp": "Telegram accepted the request for {phone}.",
  "tgSetup.codeHelpApp":
    'Telegram sent the code as a message inside the Telegram app, in the chat named "Telegram" (not as an SMS). Open it on a phone or computer where this account is already logged in.',
  "tgSetup.codeHelpSms": "Telegram sent the code by SMS to {phone}.",
  "tgSetup.codeHelpCall": "Telegram will call {phone} and read the code out.",
  "tgSetup.codeHelpEmail":
    "Telegram wants an e-mail verification step that TeleVault cannot perform, so this number cannot be linked right now.",
  "tgSetup.codeSubmit": "Verify",
  "tgSetup.verifying": "Verifying…",
  "tgSetup.passwordLabel": "Telegram password (2FA)",
  "tgSetup.passwordHelp":
    "This account has two-factor authentication enabled - enter your Telegram password to finish linking.",
  "tgSetup.passwordSubmit": "Finish linking",
  "tgSetup.startOver": "Start over",
  "tgSetup.qrButton": "Link with a QR code",
  "tgSetup.relinkNote":
    "You are replacing the current link. It keeps working until the new one succeeds, and Cancel leaves it untouched. Either way, the old session is NOT ended automatically: it stays in your Telegram devices until you end it - in TeleVault's Settings tab (Telegram devices) or in Telegram under Settings → Devices.",
  "tgSetup.relinkCredentialsNote":
    "Saving new API credentials signs this account out of TeleVault until you link Telegram again (the archiver cannot run in between). Cancel keeps the current link. The session also stays in Telegram's device list, and once it is cleared here TeleVault can no longer end it - so end it first (Settings tab → Telegram devices) if you want it gone.",
  "tgSetup.unlinkNotEnded":
    "Telegram was unlinked here, but TeleVault could not end its session inside Telegram. Remove it yourself under Telegram's Settings → Devices.",
  "tgSetup.cancelRelink": "Cancel - keep the current link",
  "tgSetup.relinkingBar": "You are relinking your Telegram account.",
  "tgSetup.deviceNote":
    "Heads-up: every time you link - even the same account on the same computer - Telegram adds a new entry under Settings → Devices. Earlier ones are not ended automatically; you can end them from TeleVault's Settings tab (Telegram devices) or in Telegram itself.",
  "tgSetup.qrPrimaryHint":
    "The quickest way: scan a QR code with Telegram on your phone. No login code is needed.",
  "tgSetup.phoneAlternative": "Or use your phone number and a login code",
  "tgSetup.qrIntro":
    "Scan this code with Telegram on your phone. No login code is needed.",
  "tgSetup.qrStep1": "Open Telegram on your phone.",
  "tgSetup.qrStep2": "Go to Settings → Devices → Link Desktop Device.",
  "tgSetup.qrStep3":
    "Point the camera at the code. It refreshes itself about every 30 seconds.",
  "tgSetup.qrWarning":
    "Only scan a QR code you generated yourself, on this page. Anyone who scans a code someone else made would hand them access to your account.",
  "tgSetup.qrAlt": "Telegram login QR code",
  "tgSetup.qrLoading": "Preparing the QR code…",
  "tgSetup.qrCancel": "Back",
  "tgSetup.qrExpired":
    "The QR code expired or the attempt failed. Start again.",
  "tgSetup.linkedBadge": "Linked",
  "tgSetup.endedBadge": "Session ended",
  "tgSetup.endedBody":
    "Telegram no longer accepts TeleVault's saved session - it was ended under Telegram's Settings → Devices, or by Telegram itself. Your archived messages are untouched. Link again to continue archiving.",
  "tgSetup.relinkEndedButton": "Link again",
  "tgSetup.linkedBody":
    "Your Telegram account is linked for this session. Relinking replaces the saved session with a new one; the old session is not ended automatically (see Settings → Telegram devices). “Linked” means TeleVault holds a saved login for your account. If you or Telegram end that session elsewhere, TeleVault only notices the next time the archiver tries to connect (when you press Start), so this page can keep saying “linked” until then.",
  "tgSetup.relinkButton": "Relink a different account",
  "tgSetup.unlinkButton": "Unlink Telegram",
  "tgSetup.unlinking": "Unlinking…",
  "tgSetup.unlinkConfirm":
    "Disconnect this Telegram account? Your archived messages are kept - you can relink anytime with the same API credentials. TeleVault also ends its own session in Telegram, so it disappears from Settings → Devices.",
  "tgSetup.archiveTitle": "Archive database",
  "tgSetup.archiveIntro":
    "Each account gets its own database to store archived messages, separate from every other account on this instance.",
  "tgSetup.archiveStatusChecking": "Checking archive status…",
  "tgSetup.archiveStatusReady":
    "Archive database ready - {count} messages stored.",
  "tgSetup.archiveStatusMissing": "No archive database yet.",
  "tgSetup.archiveStatusUnavailable":
    "An archive is on record but couldn't be reached just now. Try again shortly, or contact your administrator.",
  "tgSetup.archiveStatusMisconfigured":
    "An archive is on record but was never actually created. This cannot be fixed by retrying - contact your administrator immediately.",
  "tgSetup.provisionButton": "Create archive database",
  "tgSetup.provisioning": "Creating…",
  "tgSetup.refreshStatus": "Refresh",
  "tgSetup.allSetBody":
    "Telegram is linked and your archive database is ready. You can head to your chats now.",
  "tgSetup.continueToChats": "Continue to Chats",
  "tgSetup.skipForNow": "Skip for now - go to Chats",

  "error.invalidInput":
    "Some of the values you entered are not valid. Check the lengths and allowed characters and try again.",
  "error.invalidApiCredentials":
    "That api_id/api_hash pair isn't valid. Double-check the values from my.telegram.org.",
  "error.telegramCredentialsMissing":
    "Save your Telegram API credentials first.",
  "error.telegramInvalidPhone": "That phone number isn't valid.",
  "error.telegramFloodWait":
    "Telegram is asking us to slow down. Wait a few minutes before trying again.",
  "error.telegramNoPendingLink":
    "That verification attempt expired. Sending a new code.",
  "error.telegramTooManyAttempts": "Too many attempts. Sending a new code.",
  "error.telegramPasswordRequired":
    "This account needs its Telegram password to finish linking.",
  "error.telegramCodeRequired": "The verification code is required.",
  "error.telegramInvalidPassword": "That password wasn't correct.",
  "error.telegramInvalidCode": "That code wasn't correct.",
  "error.telegramQrNotScanned": "Scan the QR code with Telegram first.",
  "error.telegramSessionInvalid":
    "Telegram no longer accepts TeleVault's saved session (it was ended elsewhere). Link your Telegram account again.",
  "error.telegramSessionUnreadable":
    "TeleVault's saved Telegram session is unreadable. Link your Telegram account again.",
  "error.telegramSessionTooNew":
    "Telegram does not let a session end other devices until it is about a day old. Try again later.",
  "error.telegramDeviceNotFound": "That device is already gone from Telegram.",
  "error.telegramCannotEndCurrent":
    'That is TeleVault\'s own session. Use "Unlink Telegram" to end it.',
  "error.telegramUnreachable":
    "Could not reach Telegram right now. Try again shortly.",
  "error.stopArchiverFirst":
    "Stop the archiver (and any backfill) first - it is using this Telegram session.",
  "error.telegramCodeExpired": "That code expired. Sending a new one.",
  "error.archiveOutdated":
    "Your archive database needs updating before this can be saved (blocking a chat, an ignore rule, naming a sender, pinning a chat). Ask whoever runs this TeleVault to apply the database update (python scripts/migrate_archives.py).",
  "error.databaseNotMigrated":
    "The database has not been set up or updated yet. Ask whoever runs this TeleVault to run the database migrations (see RUNBOOK.md).",
  "error.tooManyPins": "Ten chats are already pinned. Unpin one first.",
  "error.blocklistFull":
    "The blocked-chats list is full. Unblock a chat first.",
  "error.ignoreRuleExists":
    "There is already a rule with this text. Remove it first if you want to change where it applies.",
  "error.ignoreRulesFull":
    "The list of ignore rules is full. Remove a rule first.",
  "error.chatNotFound": "That chat isn't in your archive.",
  "error.senderNotFound": "That sender isn't in your archive.",
  "error.displayNamesFull":
    "The list of display names is full. Remove one first.",
  "error.archiveAlreadyProvisioned":
    "This account already has an archive database.",
  "error.provisioningPermissionDenied":
    "The database role TeleVault connects as doesn't have permission to create databases. Contact your administrator.",

  // Admin panel (web/js/views/admin.js)
  "admin.usersCardTitle": "Users",
  "admin.roleAdmin": "Admin",
  "admin.statusLocked": "Locked",
  "admin.youLabel": "(you)",
  "admin.adminLabel": "Admin account",
  "admin.lockButton": "Lock",
  "admin.unlockButton": "Unlock",
  "admin.deleteButton": "Delete",
  "admin.wipeFilesButton": "Remove files",
  "admin.tgLinked": "Telegram linked",
  "admin.tgNotLinked": "Telegram not linked",
  "admin.tgSessionEnded": "Telegram session ended",
  "admin.archiveSet": "Archive set up",
  "admin.archiveMissing": "No archive",
  "admin.createdLabel": "Created",
  "admin.lastLoginLabel": "Last login",
  "admin.lockConfirm":
    "Lock this account? They won't be able to log in until you unlock it.",
  "admin.unlockConfirm": "Unlock this account?",
  "admin.invitesCardTitle": "Invites",
  "admin.invitesCardBody":
    "Create a single-use invite token for someone to register with. Hand it to them directly - anyone who has it can register before it expires.",
  "admin.expiresHoursLabel": "Expires in (hours)",
  "admin.createInviteButton": "Create invite",
  "admin.creatingInvite": "Creating…",
  "admin.noInvitesYet": "No invites created yet.",
  "admin.inviteCreatedLabel":
    "Invite created - copy it now, it won't be shown again:",
  "admin.inviteExpiresLabel": "Expires",
  "admin.inviteUnused": "Not used yet",
  "admin.inviteUsedBy": "Used by",
  "admin.inviteUsedByDeleted": "(account since deleted)",
  "admin.deleteConfirmTitle": "Delete account",
  "admin.deleteConfirmMessage":
    "This permanently deletes the account, its archive database, and its Telegram link.",
  "admin.wipeFilesConfirmTitle": "Remove saved files",
  "admin.wipeFilesConfirmMessage":
    "This permanently deletes every photo, video, voice message, audio file and document saved for this account, to free disk space. Their messages and text are kept. Files of messages already deleted in Telegram can never be saved again. The account owner is told.",
  "admin.wipeFilesDone": "Removed {n} files and freed {size}.",
  "admin.wipeFilesOutdated":
    "This account's archive has not been updated yet. Run python scripts/migrate_archives.py first.",
  "admin.searchUsersPlaceholder": "Search users by name…",
  "admin.searchInvitesPlaceholder": "Search invites by used-by name or #id…",
  "admin.noMatches": "Nothing matches your search.",
  "admin.inviteStatusUsed": "Used",
  "admin.inviteStatusExpired": "Expired",
  "admin.inviteStatusActive": "Active",
  "admin.inviteExpiredOnLabel": "Expired",
  "admin.inviteDeleteButton": "Delete",
  "admin.inviteDeleteConfirm":
    "Delete this invite? Its token stops working immediately. Used invites can't be deleted.",
  // Shared in-app dialogs (web/js/lib/dialog.js)
  "dialog.ok": "OK",
  "dialog.save": "Save",
  "dialog.confirm": "Confirm",
  "dialog.typedInputLabel": 'Type "{value}" to confirm',
  "dialog.typedBlank": "Type the text exactly as shown to continue.",
  "dialog.typedMismatch":
    "That doesn't match. Check spelling and capitalization.",
  // 404 page (web/404.html)
  "notFound.title": "This page wasn't archived",
  "notFound.body":
    "Nothing lives at this address. Unlike your messages, this page was never saved.",
  "notFound.button": "Back to your archive",
  "admin.copyButton": "Copy",
  "admin.copied": "Copied",
  "admin.copyManual": "Selected - press Ctrl+C",
  "admin.storageCardTitle": "Storage",
  "admin.storageIntro":
    "How much disk TeleVault takes (downloaded files and databases), how full the server's disk is, and what each account takes against its limit. Only sizes are shown, never anyone's files or messages.",
  "admin.storageShareTitle": "TeleVault's share",
  "admin.storageShareBudget":
    "{used} used of the {capacity} budget ({percent}%).",
  "admin.storageShareDisk":
    "{used} used of the whole {capacity} disk ({percent}%).",
  "admin.storageBreakdown":
    "Downloaded files {files} · archive databases and control database {databases}.",
  "admin.storageServerTitle": "Whole disk",
  "admin.storageDiskNote":
    "The disk figure counts everything on it, not only TeleVault: other sites and the system itself too. Set STORAGE_BUDGET_GB in the server's .env to measure TeleVault against a share of the disk instead.",
  "admin.storageLimitNote":
    "Default files limit: {default} per account. A custom limit changes that account's Files bar at once and what is downloaded the next time its archiver starts. Files already stored are never removed. Sizes are read from the disk, so a half-finished download counts too.",
  "admin.limitChange": "Change limit",
  "admin.limitLabel": "Limit, GB",
  "admin.limitSave": "Save",
  "admin.limitUseDefault": "Use default",
  "admin.limitCancel": "Cancel",
  "admin.limitCustomBadge": "Custom limit",
  "admin.limitSaved": "Limit saved.",
  "admin.limitNotMigrated":
    "The control database needs updating first: run `alembic -c alembic_control.ini upgrade head` on the server, then try again.",
  "admin.limitFailed": "Could not save the limit.",
  "admin.storageRefresh": "Refresh",
  "admin.storageServerLine":
    "{used} used of {total} ({percent}%), {free} free.",
  "admin.storageAccountsTitle": "Accounts, biggest first",
  "admin.storageUserFiles": "Files {used} of {limit} ({percent}%)",
  "admin.storageDatabase": "Archive database {size}",
  "admin.storageNoArchive": "No archive",
  "admin.storageNear": "Near the limit",
  "admin.storageDiskNear": "Disk almost full",
  "admin.storageDiskOver": "Disk full",
  "admin.storageOver": "Over the limit",
  "admin.storageLoadFailed": "Could not load the storage numbers.",
  "auth.invalidInput":
    "Some of the entered values aren't acceptable. Please check them and try again.",
  // Footer / legal pages
  "app.releaseStage": "Private Beta",
  "legal.tosLink": "Terms of Service",
  "legal.privacyLink": "Privacy Policy",
  "legal.backHome": "← Back to TeleVault",
  "legal.pageNote":
    "This document is provided in English. If a translation is ever provided, the English version prevails.",
  // Registration consent checkbox - link text sits in the sentence, so it needs its own grammatical form per language
  "register.termsPrefix": "I agree to the ",
  "register.termsTosLink": "Terms of Service",
  "register.termsMiddle": " and acknowledge the ",
  "register.termsPrivacyLink": "Privacy Policy",
  // Sign-in / registration errors (api/routes/auth.py reason codes)
  "error.invalidCredentials": "Incorrect username or password.",
  "error.loginRateLimitedIp":
    "Too many failed login attempts from this address. Try again later.",
  "error.loginRateLimitedAccount":
    "Too many failed login attempts for this account. Try again later.",
  "error.accountLocked": "This account is locked. Contact an administrator.",
  "error.adminExists":
    "An admin account already exists. Ask your administrator for an invite.",
  "error.usernameTaken": "That username is already taken.",
  "error.inviteInvalid":
    "That invite token is invalid, expired, or already used.",
  "error.termsNotAccepted":
    "You must agree to the Terms of Service and acknowledge the Privacy Policy to create an account.",

  // Chat view (web/js/views/chat-view.js) - the .one/.few/.many/.other families are picked by the language's plural rules (plural() in that file)
  "cv.panelLabel": "Chats panel",
  "cv.switchLabel": "What to list",
  "cv.modeChats": "Chats",
  "cv.modeMessages": "Messages",
  "cv.modeDeleted": "Deleted",
  "cv.searchLabel": "Search",
  "cv.searchChats": "Search chats…",
  "cv.conversationLabel": "Conversation",
  "cv.noChatMatch": "No chat matches your search.",
  "cv.loadMore": "Load more",
  "cv.deletedShort": "Deleted",
  "cv.editedCount": "{n} edited",
  "cv.deletedCount": "{n} deleted",
  "cv.mediaCount": "{n} media",
  "cv.unsavedMedia": "{n} unsaved media",
  "cv.unsavedMediaRun": "{n} unsaved media. Run the archiver to save them.",
  "cv.unsavedOrderTip":
    "Files are saved in one queue for all your chats, in the order TeleVault first recorded their messages - not chat by chat and not by message date. With unsaved files in several chats, older files of one chat can come after newer files of another.",
  "cv.unreadCount": "Unread: {n}",
  "cv.messagesCount.one": "{n} message",
  "cv.messagesCount.other": "{n} messages",
  "cv.editedTimes.one": "Edited once",
  "cv.editedTimes.other": "Edited {n} times",
  "cv.editedUnknown": "Edited",
  "cv.editedTimeTitle": "Original message: {original}\nLast edited: {edited}",
  "cv.deletedPreserved": "Deleted {time}",
  "cv.versionOriginal": "Original",
  "cv.textWithheld": "Text not saved (switched off in Settings)",
  "cv.noHistory": "No earlier versions were stored.",
  "cv.selectChat": "Select a chat to read its archive.",
  "cv.back": "Back to chats",
  "cv.jumpLatest": "Latest messages",
  "cv.readOnly": "Archive view - read-only",
  "cv.unreadBar": "Unread messages",
  "cv.receiptRead": "Read",
  "cv.receiptSent":
    "Sent. Not read yet - or the person has hidden their read receipts.",
  "cv.unreadDismiss": "Dismiss",
  "cv.unreadDismissHint":
    "Treat everything shown here as read in TeleVault. Nothing is marked as read in Telegram, so nobody sees a read receipt.",
  "cv.blockedBadge": "Not archived",
  "cv.block": "Block this chat",
  "cv.blockTitle": "Block “{name}”?",
  "cv.blockMessage":
    "From now on nothing new from this chat is saved. Messages that are already archived stay.\n\nAnything that arrives while the chat is blocked is never saved, and unblocking it later cannot bring that back.\n\nYou can undo this under Settings → Chats not archived.",
  "cv.blockConfirm": "Stop archiving this chat",
  "cv.unblock": "Archive this chat again",
  "cv.unblockTitle": "Archive “{name}” again?",
  "cv.unblockMessage":
    "New messages from this chat are saved again, starting with the next one.\n\nNothing that arrived while the chat was blocked was stored, so those messages will not appear. Messages archived earlier are untouched.",
  "cv.unblockConfirm": "Archive again",
  "cv.you": "You",
  "cv.pin": "Pin to top",
  "cv.unpin": "Unpin",
  "cv.pinHint":
    "Keep this chat at the top of the chat list, and its deletions at the top of Deleted. Only in TeleVault: Telegram is not touched.",
  "cv.unpinHint": "Take this chat off the top of the lists.",
  "cv.pinnedMark": "Pinned",
  "cv.purge": "Delete stored data",
  "cv.purgeTitle": "Delete everything stored for “{name}”?",
  "cv.purgeMessage":
    "This removes everything TeleVault stored for this chat, for good: its messages, edit history, saved copies of deleted messages and backfill history. It cannot be undone.\n\nYour Telegram account is not touched. If the chat is not blocked and writes to you again, it is archived again from that message on.",
  "cv.purgeConfirm": "Delete for good",
  "cv.purgeAlsoUnblock":
    "Also stop blocking this chat (archive it again if it writes to me)",
  "cv.purgeDone":
    "Deleted. Messages removed: {messages}. Edits removed: {edits}.",
  "cv.purgeRuleKept":
    "The chat is still on the “Chats not archived” list, so new messages from it are not saved.",
  "error.messageNotFound": "That message isn't in this chat.",

  // Chat view, step D - narrowing, search, date jump, panel overlay and resizer
  "cv.panelToggle": "Show the chats list",
  "cv.resizeLabel": "Resize the chats panel",
  "cv.filterLabel": "Which messages to show",
  "cv.kind.all": "All",
  "cv.kind.edited": "Edited",
  "cv.kind.deleted": "Deleted",
  "cv.chatSearchPlaceholder": "Search in this chat…",
  "cv.chatSearchLabel": "Search in this chat",
  "cv.dateLabel": "Jump to a date",
  "cv.filterQuery": "Showing messages containing “{q}”.",
  "cv.filterEdited": "Showing only edited messages.",
  "cv.filterEditedQuery": "Showing only edited messages containing “{q}”.",
  "cv.filterDeleted": "Showing only deleted messages.",
  "cv.filterDeletedQuery": "Showing only deleted messages containing “{q}”.",
  "cv.files.label": "File type",
  "cv.files.photo": "Photos",
  "cv.files.video": "Videos",
  "cv.files.voice": "Voice messages",
  "cv.files.audio": "Audio",
  "cv.files.document": "Files",
  "cv.filterFile": "Showing only messages with a file of type: {types}.",
  "cv.filterFileAlso": "File type: {types}.",
  "cv.clearFilter": "Show all messages",
  "cv.showInContext": "Show in context",
  "cv.noMatch": "No messages match.",
  "cv.emptyChat": "No messages are stored for this chat yet.",

  // Display names and name history (Phase 3)
  "sender.open": "Rename this sender or see their earlier names",
  "sender.title": "Sender: {name}",
  "sender.message":
    "Give this person a name of your own. It is shown only here in TeleVault: nothing is sent to Telegram, and the archived messages are not changed.",
  "sender.fieldLabel": "Your name for them",
  "sender.save": "Save",
  "sender.renameChat": "Give this person a name of your own",
  "sender.historyOpen": "Names this person has been seen under",
  "sender.historyDialogTitle": "Names: {name}",
  "sender.historyMessage":
    "Every name TeleVault has seen this person under, newest first.",
  "sender.remove": "Remove my name",
  "sender.blank": "Type a name, or use “Remove my name”.",
  "sender.blankNew": "Type a name first.",
  "sender.historyTitle": "Names TeleVault has seen",
  "sender.firstSeen": "first seen {date}",
  "sender.seenOn": "seen {date}",
  "sender.noName": "(no name)",
  "sender.noChanges":
    "No name change has been seen yet. A change is noticed when the person writes next, so the date is when TeleVault saw it, not when they changed it.",
  // Call labels (js/lib/call-labels.js): the archive stores them in English; these are their display forms.
  "call.voice": "Voice call",
  "call.video": "Video call",
  "call.generic": "Call",
  "call.missed": "[Missed call]",
  "call.declined": "[Declined call]",
  "call.endedDisconnected": "[Call ended (disconnected)]",
  "call.unknown": "unknown outcome",
  "call.disconnected": "disconnected",
  "call.sec": "{n} sec",
  "call.minSec": "{m} min {s} sec",

  // Guide tab (views/guide.js, lib/guide-content.js)
  "nav.guide": "Guide",
  "guide.lead":
    "What each part of TeleVault does and how to use it. Jump to a topic below; every step says where to click.",
  "guide.tocLabel": "Guide topics",
  "guide.zoom": "Enlarge picture",
  "guide.backToTop": "Back to top",

  "guide.s.start": "Getting started",
  "guide.s.start.intro": "From an invite to your first archived message.",
  "guide.start.register.t": "Create your account",
  "guide.start.register.b":
    "Ask the person who runs this TeleVault for an invite. On the sign-up page enter a username, a password and the invite token, tick the agreement and continue.\nThe very first account on a new installation uses the bootstrap token instead and becomes the admin.",
  "guide.start.link.t": "Link your Telegram account",
  "guide.start.link.w": "Set up Telegram page, shown right after sign-up",
  "guide.start.link.b":
    "First enter your own Telegram API ID and API hash (you get them at my.telegram.org). Then scan the QR code with Telegram on your phone; the phone-number-and-code way is under the QR code.\nOnly scan a code you generated yourself, on this page.",
  "guide.start.archive.t": "Create your archive",
  "guide.start.archive.b":
    "Press Create archive database. Every account gets its own database, separate from everyone else's on this installation. When it says everything is set, continue to Chats.",
  "guide.start.block.t": "Choose what not to archive, before you start",
  "guide.start.block.w": "Settings → Chats not archived",
  "guide.start.block.b":
    "Right after linking, the list shows your Telegram chats and channels. Pick a chat and press Stop archiving for each one you do not want stored, so even the first messages are filtered.\nAnything that arrives while a chat is blocked is never stored.",
  "guide.start.run.t": "Start the archiver",
  "guide.start.run.w": "Bottom of the left menu: the Start button",
  "guide.start.run.b":
    "Nothing is archived until the archiver is running. Press Start; the button then shows Archiver running. It keeps running in the background and records new messages as they arrive.",

  "guide.s.reading": "Reading your archive",
  "guide.s.reading.intro":
    "Chats, messages, deleted and edited messages, files.",
  "guide.reading.chats.t": "Open a chat",
  "guide.reading.chats.w": "Chats tab",
  "guide.reading.chats.b":
    "The list on the left holds every archived chat. Type in Search chats… to narrow it, then click a chat to read it. A chat with unread messages shows how many; a bar marks where the unread ones start.\nThe archive is read-only: nothing here sends or changes anything on Telegram.",
  "guide.reading.modes.t": "Chats, Messages, Deleted",
  "guide.reading.modes.b":
    "The switch above the list changes what it shows. Chats lists conversations. Messages lists the latest messages from all chats together, and Deleted lists only the messages that were deleted, whichever chat they were in.",
  "guide.reading.deleted.t": "See what was deleted",
  "guide.reading.deleted.b":
    "A message deleted on Telegram stays in your archive and is marked Deleted with the time. Inside a chat, the filter Which messages to show lets you pick All, Edited or Deleted.\nMessages deleted before TeleVault first saw them cannot be recovered.",
  "guide.reading.search.t": "Search and jump inside a chat",
  "guide.reading.search.b":
    "Search in this chat… finds messages by their words. Jump to a date opens the chat at that day. File type narrows the chat to messages that carry photos, videos, voice messages, audio or other files.",
  "guide.reading.edits.t": "Edited messages",
  "guide.reading.edits.b":
    "A message that was edited shows Edited and how many times. Open it to see the Original and every earlier version, each with its time.",
  "guide.reading.files.t": "Photos, videos and other files",
  "guide.reading.files.b":
    "Photos appear in the chat by themselves. Videos, voice messages and audio play when you click them. PDF and plain-text files open in the browser; every other kind can only be saved. If a file is missing, its label says why (waiting, switched off, too large, no longer on Telegram).",

  "guide.s.choose": "Choosing what is saved",
  "guide.s.choose.intro": "Everything is saved unless you say otherwise.",
  "guide.choose.blocklist.t": "Stop archiving a chat",
  "guide.choose.blocklist.w":
    "Settings → Chats not archived, or Block this chat in a chat's header",
  "guide.choose.blocklist.b":
    "A blocked chat is no longer archived: no new messages and no edits. What was archived before stays. Archive again turns it back on, but messages that arrived while it was blocked are gone for good.\nThe effect starts with the next message; no restart is needed.",
  "guide.choose.ignore.t": "Ignore messages with a phrase",
  "guide.choose.ignore.w": "Settings → Ignore rules",
  "guide.choose.ignore.b":
    "Type a phrase and choose where it applies: all chats, or only the chats you tick. A message containing the phrase is not stored. Rules apply to new messages from the moment you add them.",
  "guide.choose.files.t": "Choose which files are stored",
  "guide.choose.files.w": "Settings → Files",
  "guide.choose.files.b":
    "Tick the kinds of files saved on the server's disk: photos, videos, voice messages, audio and other files. A kind you switch off is still noted in the chat but its file is not downloaded. Message text has its own tick here too.\nSwitching a kind back on also downloads the files that were held back.",

  "guide.s.backfill": "Backfill: older history",
  "guide.s.backfill.intro":
    "The live archiver only records what arrives while it runs.",
  "guide.backfill.what.t": "Fill in older messages",
  "guide.backfill.what.w": "Backfill tab",
  "guide.backfill.what.b":
    "Backfill walks the history Telegram still holds and archives what TeleVault has not seen. Choose a chat (or all chats except blocked ones), choose what to fetch (messages and files, text only, or files only), optionally set a limit per chat, then press Start backfill.\nIt is useful right after your first setup. The archiver must be running.",
  "guide.backfill.limits.t": "Waiting times and the history table",
  "guide.backfill.limits.b":
    "Telegram limits how fast history can be read, so a run can pause and a new one may have to wait (the page shows the countdown). Run history lists every run with its status, stored and skipped messages and its duration. You can cancel a run that is going.",

  "guide.s.autoread": "Auto-read",
  "guide.s.autoread.intro":
    "An optional feature that acts on your real Telegram account.",
  "guide.autoread.what.t": "What it does and what you accept",
  "guide.autoread.what.w": "Settings → Telegram → Auto-read",
  "guide.autoread.what.b":
    "For the channels and groups you choose, TeleVault marks the chat as read up to its newest message, which is the same as opening the chat and reading everything. It checks about once a minute, and reads each chat at most about once a minute.\nBecause it acts as you, you must tick the agreement first; the time you accepted is recorded and shown.",
  "guide.autoread.choose.t": "Choose the chats",
  "guide.autoread.choose.b":
    "After you tick the agreement, search the list and tick channels and groups (up to 50). Private chats cannot be chosen, so nobody gets read receipts from you. Save is active only when your choice differs from what is saved; Cancel leaves everything as it was.",

  "guide.s.storage": "Storage and cleanup",
  "guide.s.storage.intro":
    "Keeping the disk under control, and deleting on purpose.",
  "guide.storage.usage.t": "See how much space is used",
  "guide.storage.usage.w": "Settings → Files",
  "guide.storage.usage.b":
    "The card shows Storage used against its limit, how many files are saved and how many are waiting. Files that could not be saved can be tried again from here.",
  "guide.storage.cleanup.t": "Delete old messages automatically",
  "guide.storage.cleanup.w": "Settings → Automatic cleanup",
  "guide.storage.cleanup.b":
    "Off by default. When on, messages older than the number of months you choose are deleted once a day, and it first shows how many would go. Deleting cannot be undone. It runs only while the archiver is running.",
  "guide.storage.delete.t": "Delete stored data",
  "guide.storage.delete.w":
    "Settings → Delete all stored data, or Delete stored data for one chat",
  "guide.storage.delete.b":
    "This empties the archive, or one chat, for good: messages, edit history and deleted-message copies. Read the confirmation carefully. Your TeleVault account is not deleted, and new messages are stored again as usual.",

  "guide.s.account": "Your account and safety",
  "guide.s.account.intro":
    "Status, Telegram devices, appearance and the admin tools.",
  "guide.account.status.t": "The status strip",
  "guide.account.status.w": "Top of Settings",
  "guide.account.status.b":
    "It shows at a glance whether the archive database is readable, a Telegram session is saved, and the archiver is running. It refreshes by itself.\nTwo things it cannot know: “session found” only means TeleVault holds a saved login, and it learns that Telegram ended that login only when the archiver next tries to connect (press Start). The Telegram devices list is the live truth.",
  "guide.account.devices.t": "Review Telegram devices",
  "guide.account.devices.w": "Settings → Telegram devices",
  "guide.account.devices.b":
    "Press Show my devices to see every device signed in to your Telegram account, the same list as in Telegram's own settings, and end the ones you do not recognise. Every time you link TeleVault another entry appears, so old ones pile up. Stop the archiver and any backfill first.",
  "guide.account.look.t": "Language, theme and the menu",
  "guide.account.look.b":
    "At the bottom of the left menu you can switch the language (English or Ukrainian), switch between light and dark, and log out. The arrow at the top collapses the menu. In your browser's menu you can install TeleVault as an app.",
  "guide.s.admin": "For the admin: users and invites",
  "guide.s.admin.intro": "Only the admin account sees this section.",
  "guide.admin.invites.t": "Invite someone",
  "guide.admin.invites.w": "Admin tab → Invites",
  "guide.admin.invites.b":
    "Registration needs an invite. Set how many hours it stays valid and press Create invite: a single-use token appears, with a Copy button. Hand it to the person directly, because anyone who has it can register until it expires.\nThe invites list shows each one as Active, Used (and by whom) or Expired; an invite that has not been used yet can be deleted. The search box finds an invite by the name of the user who used it.",
  "guide.admin.users.t": "Manage accounts",
  "guide.admin.users.b":
    "The Users list shows every account, whether its Telegram is linked, whether its archive is set up, when it was created and when it last logged in. Lock stops an account from logging in until you press Unlock; Delete removes the account, its archive database and its Telegram link for good, after a confirmation.\nYou cannot lock or delete your own account here.\nYou see accounts, never anyone's messages: each archive is private to its owner.",

  "guide.s.trouble": "When something looks wrong",
  "guide.s.trouble.intro": "The usual causes and what to press.",
  "guide.trouble.stopped.t": "Nothing new appears: the archiver is stopped",
  "guide.trouble.stopped.b":
    "The button at the bottom of the left menu says Archiver stopped. Press Start. Messages sent while it was stopped can be filled in later with Backfill, except ones that were deleted in the meantime.",
  "guide.trouble.ended.t": "The Telegram session ended",
  "guide.trouble.ended.b":
    "If the status strip says the Telegram session ended, the device was removed in Telegram's settings or Telegram signed it out. Open Set up Telegram and link again.\nThis is only noticed when the archiver tries to connect, so until you press Start the screens can still say linked. That is expected: the app itself works without a running archiver.",
  "guide.trouble.nofile.t": "A file does not open or is missing",
  "guide.trouble.nofile.b":
    "The label under the message tells you why: waiting to be saved, not saved because that kind is switched off, too large to save, storage limit reached, no longer available on Telegram, or saving failed. Settings → Files can switch a kind back on and try again.",
  "guide.trouble.nochats.t": "The chat pickers are empty",
  "guide.trouble.nochats.b":
    "The lists of Telegram chats appear after Telegram is linked. If a list is empty, wait about a minute after starting the archiver and open the page again.",
  "guide.trouble.dberror.t": "“The database has not been set up”",
  "guide.trouble.dberror.b":
    "This is a server-side step that was skipped, not something you did. Tell whoever runs this TeleVault: the database migrations need to be run (see RUNBOOK.md).",
  "notes.title": "Notes",
  "notes.unreadLabel": "Notes ({n} unread)",
  "notes.empty": "Nothing new.",
  "notes.markAll": "Mark all read",
  "notes.more": "and {n} more not shown",
  "notes.unnamedChat": "an unnamed chat",
  "notes.deleted": "A message was deleted in {chat}",
  "notes.edited": "A message was edited in {chat}",
  "notes.backfillDone": "Backfill finished: {n} messages saved",
  "notes.backfillFailed": "Backfill stopped with an error",
  "notes.diskAlmost": "Your storage is almost full",
  "notes.diskFull": "Your storage is full: new files are not being saved",
  "notes.adminDiskAlmost": "{user}'s storage is almost full",
  "notes.adminDiskFull": "{user}'s storage is full",
  "notes.adminThrottled":
    "{user} was temporarily blocked from logging in ({n} blocked attempts)",
  "notes.filesWiped":
    "The administrator removed your saved files to free disk space. Your messages are kept.",
  "notes.mediaSavedAll": "The waiting files are saved: {n} in total",
  "notes.mediaSavedPartial":
    "The waiting files were processed: {n} saved, {missed} could not be saved. Open Files to see why.",
  "alerts.region": "Alerts",
  "alerts.stopped":
    "The archiver is stopped: new messages and deletions are not being saved.",
  "alerts.start": "Start",
  "alerts.hide": "Hide",
  "alerts.sessionEnded":
    "Telegram ended the linked session. The archiver cannot save anything until you link Telegram again.",
  "alerts.openSettings": "Open Settings",
};
