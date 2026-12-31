import asyncio
import importlib
import re
import sys
import types
import unittest
from unittest.mock import AsyncMock, MagicMock


def _install_stubs():
    # Minimal stubs for nonebot and peewee so nonebot_plugin_who_at_me can be imported
    # without needing a full NoneBot runtime or SQLite file on disk.
    nonebot = types.ModuleType("nonebot")
    driver = MagicMock()
    driver.config.dict.return_value = {}
    nonebot.get_driver = lambda: driver
    nonebot.get_plugin_config = lambda cls: cls()

    nb_log = types.ModuleType("nonebot.log")
    nb_log.logger = MagicMock()

    nb_plugin = types.ModuleType("nonebot.plugin")

    class _DummyMatcher:
        def __init__(self):
            self.handlers = []

        def handle(self):
            def dec(fn):
                self.handlers.append(fn)
                return fn
            return dec

        def got(self, *a, **kw):
            return self.handle()

        async def finish(self, *a, **kw):
            return None

        async def reject(self, *a, **kw):
            return None

    nb_plugin.on_command = lambda *a, **kw: _DummyMatcher()
    nb_plugin.on_message = lambda *a, **kw: _DummyMatcher()
    nb_plugin.on_regex = MagicMock(side_effect=lambda *a, **kw: _DummyMatcher())
    nb_plugin.PluginMetadata = lambda **kw: kw

    nb_exc = types.ModuleType("nonebot.exception")

    class ActionFailed(Exception):
        pass

    nb_exc.ActionFailed = ActionFailed

    nb_params = types.ModuleType("nonebot.params")
    nb_params.EventMessage = lambda: None
    nb_params.ArgPlainText = lambda *a, **kw: None
    nb_params.CommandArg = lambda: None

    nb_perm = types.ModuleType("nonebot.permission")
    nb_perm.SUPERUSER = object()

    nb_matcher = types.ModuleType("nonebot.matcher")
    nb_matcher.Matcher = object

    class MessageSegment:
        def __init__(self, type, data):
            self.type = type
            self.data = data

        @classmethod
        def text(cls, s):
            return str(s)

        @classmethod
        def reply(cls, mid):
            return cls("reply", {"id": str(mid)})

        def __repr__(self):
            return f"MessageSegment({self.type!r}, {self.data!r})"

    class Message(list):
        def __getitem__(self, key):
            if isinstance(key, str):
                return [seg for seg in self if seg.type == key]
            return super().__getitem__(key)

        def extract_plain_text(self):
            return "".join(str(s) for s in self if isinstance(s, str))

    class GroupMessageEvent:
        pass

    class MessageEvent:
        pass

    class Bot:
        pass

    nb_ob = types.ModuleType("nonebot.adapters.onebot.v11")
    nb_ob.Message = Message
    nb_ob.MessageSegment = MessageSegment
    nb_ob.GroupMessageEvent = GroupMessageEvent
    nb_ob.MessageEvent = MessageEvent
    nb_ob.Bot = Bot

    nb_ob_event = types.ModuleType("nonebot.adapters.onebot.v11.event")
    nb_ob_event.GroupMessageEvent = GroupMessageEvent
    nb_ob_event.MessageEvent = MessageEvent

    nb_ob_msg = types.ModuleType("nonebot.adapters.onebot.v11.message")
    nb_ob_msg.Message = Message
    nb_ob_msg.MessageSegment = MessageSegment

    nb_ob_bot = types.ModuleType("nonebot.adapters.onebot.v11.bot")
    nb_ob_bot.Bot = Bot

    nb_ob_helpers = types.ModuleType("nonebot.adapters.onebot.v11.helpers")
    nb_ob_helpers.CHINESE_AGREE_WORD = {"是"}
    nb_ob_helpers.CHINESE_DECLINE_WORD = {"否"}

    # Stub pydantic & peewee
    pydantic = types.ModuleType("pydantic")

    class BaseModel:
        def __init_subclass__(cls, **kwargs):
            super().__init_subclass__()

        @classmethod
        def parse_obj(cls, obj):
            inst = cls()
            for k, v in obj.items():
                setattr(inst, k, v)
            return inst

    pydantic.BaseModel = BaseModel
    pydantic.Extra = types.SimpleNamespace(ignore="ignore")

    peewee = types.ModuleType("peewee")
    peewee.SqliteDatabase = lambda *a, **kw: MagicMock()
    peewee.IntegerField = lambda *a, **kw: None
    peewee.CharField = lambda *a, **kw: None
    peewee.TextField = lambda *a, **kw: None
    peewee.CompositeKey = lambda *a, **kw: None

    class _Model:
        created = []

        @classmethod
        def create(cls, **kw):
            cls.created.append(kw)

    peewee.Model = _Model

    for name, mod in {
        "nonebot": nonebot,
        "nonebot.log": nb_log,
        "nonebot.plugin": nb_plugin,
        "nonebot.exception": nb_exc,
        "nonebot.params": nb_params,
        "nonebot.permission": nb_perm,
        "nonebot.matcher": nb_matcher,
        "nonebot.adapters": types.ModuleType("nonebot.adapters"),
        "nonebot.adapters.onebot": types.ModuleType("nonebot.adapters.onebot"),
        "nonebot.adapters.onebot.v11": nb_ob,
        "nonebot.adapters.onebot.v11.event": nb_ob_event,
        "nonebot.adapters.onebot.v11.message": nb_ob_msg,
        "nonebot.adapters.onebot.v11.bot": nb_ob_bot,
        "nonebot.adapters.onebot.v11.helpers": nb_ob_helpers,
        "pydantic": pydantic,
        "pydantic.v1": pydantic,
        "peewee": peewee,
    }.items():
        sys.modules[name] = mod

    return Message, MessageSegment, _Model


Message, MessageSegment, _Model = _install_stubs()
import nonebot_plugin_who_at_me as plugin  # noqa: E402


class TestQueryPattern(unittest.TestCase):
    def test_default_allows_embedded_queries(self):
        pattern = plugin.on_regex.call_args.args[0]
        self.assertRegex("刚才谁艾特我了", pattern)

    def test_strict_query_only_matches_standalone_commands(self):
        config = plugin.get_driver().config
        self.addCleanup(importlib.reload, plugin)
        with unittest.mock.patch.object(
            config.dict, "return_value", {"who_at_me_strict": True}
        ):
            importlib.reload(plugin)
            pattern = re.compile(plugin.on_regex.call_args.args[0])
            for command in ("谁艾特我", "谁@我了？", "谁圈了我", "谁 At 我?"):
                self.assertRegex(command, pattern)
            for text in ("刚才谁艾特我了", "谁艾特我就通知我", "谁说要艾特我"):
                self.assertNotRegex(text, pattern)


class TestAtAllHandling(unittest.TestCase):
    def setUp(self):
        _Model.created.clear()

    def test_reply_with_at_all_does_not_query_member_all(self):
        """Regression for #26: replying with @全体成员 should expand 'all' instead of calling get_group_member_info('all')."""
        bot = MagicMock()
        bot.get_group_member_list = AsyncMock(
            return_value=[{"user_id": 1001}, {"user_id": 1002}]
        )

        async def fake_get_member_info(group_id, user_id):
            if str(user_id) == "all":
                raise RuntimeError("群成员all不存在")
            return {"card": f"User{user_id}", "nickname": f"Nick{user_id}"}

        bot.get_group_member_info = AsyncMock(side_effect=fake_get_member_info)

        event = MagicMock()
        event.group_id = 999
        event.user_id = 1001
        event.message_id = 42
        event.sender.card = "Sender"
        event.sender.nickname = "SenderNick"
        event.reply = MagicMock(message_id=10)
        at_all = MessageSegment("at", {"qq": "all"})
        event.message = Message([at_all, MessageSegment("text", {"text": " 通知"})])
        event.original_message = Message([MessageSegment("reply", {"id": "10"}), at_all])

        handler = plugin.monitor.handlers[0]
        asyncio.run(handler(bot=bot, event=event, message=event.message))

        # get_group_member_info must not be called for @全体成员
        bot.get_group_member_info.assert_not_awaited()
        target_ids = {rec["target_id"] for rec in _Model.created}
        self.assertEqual(target_ids, {"1001", "1002"})
        for rec in _Model.created:
            self.assertIn("@全体成员", rec["message"])

    def test_create_record_at_all_skips_member_info_lookup(self):
        """create_record should not call get_group_member_info when segment qq is 'all'."""
        bot = MagicMock()
        bot.get_group_member_info = AsyncMock(side_effect=AssertionError("should not be called"))

        event = MagicMock()
        event.group_id = 999
        event.user_id = 1001
        event.message_id = 43
        event.sender.card = "Sender"
        event.sender.nickname = "SenderNick"
        event.reply = None
        event.message = Message([MessageSegment("at", {"qq": "all"})])

        asyncio.run(plugin.create_record(bot=bot, event=event, target_id="1002"))
        bot.get_group_member_info.assert_not_awaited()
        self.assertEqual(len(_Model.created), 1)
        self.assertIn("@全体成员", _Model.created[0]["message"])

    def test_create_record_normal_at_uses_segment_qq(self):
        """create_record should look up each @ segment's own qq instead of target_id."""
        bot = MagicMock()
        bot.get_group_member_info = AsyncMock(
            side_effect=lambda group_id, user_id: {"card": f"Card{user_id}", "nickname": ""}
        )

        event = MagicMock()
        event.group_id = 999
        event.user_id = 1001
        event.message_id = 44
        event.sender.card = "Sender"
        event.sender.nickname = "SenderNick"
        event.reply = None
        event.message = Message([
            MessageSegment("at", {"qq": "2001"}),
            MessageSegment("at", {"qq": "2002"}),
        ])

        asyncio.run(plugin.create_record(bot=bot, event=event, target_id="2001"))
        self.assertEqual(len(_Model.created), 1)
        self.assertEqual(_Model.created[0]["message"], ["@Card2001", "@Card2002"])


if __name__ == "__main__":
    unittest.main()
