"""
Public re-exports for all Pydantic response models.
 
Import from here rather than from individual submodules so callers are insulated from internal restructuring:
 
    from api.schemas import MessageOut, ChatSummary, StatsOut
"""

from .alerts import AlertsOut, NoteOut
from .chat import BackfillChatOut, BackfillChatsOut, ChatOut, ChatSummary, ChatOption, ChatPurgedOut, PinIn, UnreadDismissIn
from .message import SenderOut, EditOut, DeletionOut, MessageOut, MessageDetail, ChatWindowOut
from .stats import ChatStatRow, StatsOut
from .auto_read import AutoReadChatOut, AutoReadIn, AutoReadOut
from .common import PaginatedResponse, HealthOut
from .auth import RegisterIn, LoginIn, AccessTokenOut, UserOut
from .telegram import (
    TelegramCredentialsIn,
    TelegramCredentialsOut,
    TelegramSendCodeIn,
    TelegramSendCodeOut,
    TelegramConfirmIn,
    TelegramConfirmOut,
    TelegramQrStartOut,
    TelegramQrPollOut,
    TelegramStatusOut,
    TelegramUnlinkOut,
    TelegramDeviceOut,
    TelegramDevicesOut,
    TelegramDeviceEndedOut,
)
from .archive import (
    ArchiveClearedOut,
    ArchiveOwnerOut,
    ArchiveProvisionOut,
    RetentionIn,
    RetentionOut,
    RetentionPreviewIn,
    RetentionPreviewOut,
)
from .ingest import (
    BlockedChatOut,
    BlocklistOut,
    BlockedChatRemovedOut,
    IgnoreRuleIn,
    IgnoreRuleChatOut,
    IgnoreRuleOut,
    IgnoreRulesOut,
    IgnoreRuleRemovedOut,
)
from .sender import (
    DisplayNameIn,
    DisplayNameOut,
    DisplayNameItem,
    DisplayNamesOut,
    DisplayNameRemovedOut,
    SenderNameVersion,
    SenderDetailOut,
)
from .admin import (
    AdminUserOut,
    AdminWipeFilesIn,
    AdminWipeFilesOut,
    AdminUserListOut,
    AdminActionOut,
    AdminUserDeleteOut,
    AdminInviteCreateIn,
    AdminInviteOut,
    AdminInviteListItemOut,
    AdminInviteListOut,
    AdminMediaLimitIn,
    AdminStorageOut,
    AdminStorageServerOut,
    AdminStorageUserOut,
)

__all__ = [
    # auto-read
    "AutoReadChatOut",
    "AutoReadIn",
    "AutoReadOut",
    # chat
    "BackfillChatOut",
    "BackfillChatsOut",
    "ChatOut",
    "ChatSummary",
    "ChatOption",
    "ChatPurgedOut",
    "PinIn",
    "UnreadDismissIn",
    # message
    "SenderOut",
    "EditOut",
    "DeletionOut",
    "MessageOut",
    "MessageDetail",
    "ChatWindowOut",
    # stats
    "ChatStatRow",
    "StatsOut",
    # common
    "PaginatedResponse",
    "AlertsOut",
    "NoteOut",
    "HealthOut",
    # auth
    "RegisterIn",
    "LoginIn",
    "AccessTokenOut",
    "UserOut",
    # telegram
    "TelegramCredentialsIn",
    "TelegramCredentialsOut",
    "TelegramSendCodeIn",
    "TelegramSendCodeOut",
    "TelegramQrStartOut",
    "TelegramQrPollOut",
    "TelegramConfirmIn",
    "TelegramConfirmOut",
    "TelegramStatusOut",
    "TelegramUnlinkOut",
    "TelegramDeviceOut",
    "TelegramDevicesOut",
    "TelegramDeviceEndedOut",
    # archive
    "ArchiveClearedOut",
    "ArchiveOwnerOut",
    "ArchiveProvisionOut",
    # ingest blocklist
    "BlockedChatOut",
    "BlocklistOut",
    "BlockedChatRemovedOut",
    # ingest ignore rules
    "IgnoreRuleIn",
    "IgnoreRuleChatOut",
    "IgnoreRuleOut",
    "IgnoreRulesOut",
    "IgnoreRuleRemovedOut",
    # senders
    "DisplayNameIn",
    "DisplayNameOut",
    "DisplayNameItem",
    "DisplayNamesOut",
    "DisplayNameRemovedOut",
    "SenderNameVersion",
    "SenderDetailOut",
    # admin
    "AdminUserOut",
    "AdminWipeFilesIn",
    "AdminWipeFilesOut",
    "AdminUserListOut",
    "AdminActionOut",
    "AdminUserDeleteOut",
    "AdminInviteCreateIn",
    "AdminInviteOut",
    "AdminInviteListItemOut",
    "AdminInviteListOut",
    "AdminMediaLimitIn",
    "AdminStorageOut",
    "AdminStorageServerOut",
    "AdminStorageUserOut",
]