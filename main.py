import json
import random
import time
from datetime import datetime, timedelta
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import Plain
from astrbot.api.star import Context, Star, StarTools
from astrbot.core.platform.message_session import MessageSession
from astrbot.core.platform.message_type import MessageType


DEFAULT_CONFIG = {
    "group_whitelist": [],
    "sign_points_min": 1,
    "sign_points_max": 10,
    "daily_reset_time": "00:00",
    "chat_reward_enabled": True,
    "chat_reward_probability": 0.10,
    "chat_reward_min": 1,
    "chat_reward_max": 5,
    "chat_reward_cooldown": 10,
}


class QiandaoPlugin(Star):
    def __init__(self, context: Context, config: dict = None):
        super().__init__(context)
        self.config = config or {}
        self.plugin_dir = Path(__file__).parent
        self.config_path = self.plugin_dir / "config.json"
        self.data_dir = Path(StarTools.get_data_dir("astrbot_qiandao"))
        self.data_dir.mkdir(exist_ok=True)
        self.qiandao_path = self.data_dir / "qiandao_data.json"
        self.shop_path = self.data_dir / "shop_data.json"

        file_config = self._load_json(self.config_path, DEFAULT_CONFIG)
        self.config = self._merge_config(file_config, self.config)
        self.qiandao_data = self._load_json(self.qiandao_path, {})
        self.shop_data = self._load_json(self.shop_path, {})

    def _load_json(self, path: Path, default):
        try:
            if path.exists():
                with path.open("r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            logger.error(f"[astrbot_qiandao] 读取文件失败: {path} - {e}")
        return default

    def _save_qiandao_data(self):
        try:
            with self.qiandao_path.open("w", encoding="utf-8") as f:
                json.dump(self.qiandao_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"[astrbot_qiandao] 保存签到数据失败: {e}")

    def _save_shop_data(self):
        try:
            with self.shop_path.open("w", encoding="utf-8") as f:
                json.dump(self.shop_data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"[astrbot_qiandao] 保存商城数据失败: {e}")

    def _merge_config(self, file_config: dict, runtime_config: dict) -> dict:
        result = dict(DEFAULT_CONFIG)
        result.update(file_config or {})
        result.update(runtime_config or {})

        result["group_whitelist"] = [str(item) for item in result.get("group_whitelist", []) or []]
        result["sign_points_min"] = self._safe_int(result.get("sign_points_min"), 1)
        result["sign_points_max"] = self._safe_int(result.get("sign_points_max"), 10)
        if result["sign_points_min"] < 0:
            result["sign_points_min"] = 0
        if result["sign_points_max"] < result["sign_points_min"]:
            result["sign_points_max"] = result["sign_points_min"]

        reset_time = str(result.get("daily_reset_time", "00:00") or "00:00").strip()
        if not self._parse_reset_time(reset_time):
            reset_time = "00:00"
        result["daily_reset_time"] = reset_time

        result["chat_reward_enabled"] = bool(result.get("chat_reward_enabled", True))
        try:
            probability = float(result.get("chat_reward_probability", 0.10))
        except Exception:
            probability = 0.10
        result["chat_reward_probability"] = max(0.0, min(1.0, probability))
        result["chat_reward_min"] = max(1, self._safe_int(result.get("chat_reward_min"), 1))
        result["chat_reward_max"] = max(1, self._safe_int(result.get("chat_reward_max"), 5))
        if result["chat_reward_max"] < result["chat_reward_min"]:
            result["chat_reward_max"] = result["chat_reward_min"]
        result["chat_reward_cooldown"] = max(0, self._safe_int(result.get("chat_reward_cooldown"), 10))
        return result

    def _safe_int(self, value, default: int = 0) -> int:
        try:
            return int(value)
        except Exception:
            return default

    def _parse_reset_time(self, value: str) -> tuple[int, int] | None:
        try:
            hour_text, minute_text = str(value).split(":", 1)
            hour = int(hour_text)
            minute = int(minute_text)
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return hour, minute
        except Exception:
            pass
        return None

    def _today(self) -> str:
        now = datetime.now()
        hour, minute = self._parse_reset_time(self.config.get("daily_reset_time", "00:00")) or (0, 0)
        reset_at = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if now < reset_at:
            now -= timedelta(days=1)
        return now.strftime("%Y-%m-%d")

    def _get_group_id(self, event: AstrMessageEvent) -> str:
        try:
            if hasattr(event, "get_group_id") and callable(event.get_group_id):
                val = event.get_group_id()
                if val:
                    return str(val).strip()
        except Exception:
            pass

        candidates = [
            getattr(event, "group_id", None),
            getattr(event.message_obj, "group_id", None),
            getattr(event.message_obj, "group", None),
        ]
        for val in candidates:
            if val:
                return str(val).strip()
        return ""

    def _get_user_id(self, event: AstrMessageEvent) -> str:
        try:
            return str(event.get_sender_id())
        except Exception:
            sender = getattr(event.message_obj, "sender", None)
            return str(getattr(sender, "user_id", "unknown"))

    def _get_display_name(self, event: AstrMessageEvent) -> str:
        sender = getattr(event.message_obj, "sender", None)
        candidates = [
            getattr(sender, "card", None),
            getattr(sender, "nickname", None),
            getattr(sender, "remark", None),
            getattr(event.message_obj, "sender_card", None),
            getattr(event.message_obj, "sender_nickname", None),
        ]
        for name in candidates:
            text = str(name or "").strip()
            if text:
                return text
        return self._get_user_id(event)

    def _is_group_whitelisted(self, group_id: str) -> bool:
        whitelist = self.config.get("group_whitelist", []) or []
        if not whitelist:
            return True
        if not group_id:
            return False
        return str(group_id) in {str(item) for item in whitelist}

    def _is_owner(self, event: AstrMessageEvent) -> bool:
        sender = getattr(event.message_obj, "sender", None)
        candidates = [
            getattr(sender, "role", None),
            getattr(event.message_obj, "sender_role", None),
            getattr(event, "sender_role", None),
            getattr(event, "role", None),
        ]
        for role in candidates:
            if str(role or "").lower() == "owner":
                return True

        bool_flags = [
            getattr(sender, "is_owner", None),
            getattr(event.message_obj, "is_owner", None),
            getattr(event, "is_owner", None),
        ]
        if any(flag is True for flag in bool_flags):
            return True

        logger.info(
            "[astrbot_qiandao] 无法确认群主身份, sender_role=%s event_role=%s sender=%s",
            getattr(event.message_obj, "sender_role", None),
            getattr(event, "role", None),
            sender,
        )
        return False

    def _is_admin_or_owner(self, event: AstrMessageEvent) -> bool:
        if self._is_owner(event):
            return True

        sender = getattr(event.message_obj, "sender", None)
        candidates = [
            getattr(sender, "role", None),
            getattr(event.message_obj, "sender_role", None),
            getattr(event, "sender_role", None),
            getattr(event, "role", None),
        ]
        for role in candidates:
            if str(role or "").lower() == "admin":
                return True

        bool_flags = [
            getattr(sender, "is_admin", None),
            getattr(event.message_obj, "is_admin", None),
        ]
        if any(flag is True for flag in bool_flags):
            return True

        logger.info(
            "[astrbot_qiandao] 无法确认管理员身份, sender_role=%s event_role=%s sender=%s",
            getattr(event.message_obj, "sender_role", None),
            getattr(event, "role", None),
            sender,
        )
        return False

    def _ensure_group_data(self, group_id: str):
        if group_id not in self.qiandao_data:
            self.qiandao_data[group_id] = {
                "users": {},
                "user_names": {},
            }
        self.qiandao_data[group_id].setdefault("users", {})
        self.qiandao_data[group_id].setdefault("user_names", {})

    def _ensure_shop_global(self):
        self.shop_data.setdefault("items", {})

    def _ensure_user_data(self, group_id: str, user_id: str, display_name: str = "") -> dict:
        self._ensure_group_data(group_id)
        group_data = self.qiandao_data[group_id]
        if user_id not in group_data["users"]:
            group_data["users"][user_id] = {
                "points": 0,
                "last_sign_date": "",
                "total_sign_count": 0,
                "total_points_earned": 0,
            }
        if display_name:
            group_data["user_names"][user_id] = display_name
        return group_data["users"][user_id]

    def _format_user_label(self, user_id: str, user_names: dict | None = None) -> str:
        user_names = user_names or {}
        name = str(user_names.get(user_id, "") or "").strip()
        if name and name != user_id:
            return f"{name}（{user_id}）"
        return user_id

    def _format_points_ranking(self, group_id: str, top_n: int = 10) -> str:
        self._ensure_group_data(group_id)
        group_data = self.qiandao_data[group_id]
        users = group_data.get("users", {})
        if not users:
            return "暂无排行数据"

        sorted_users = sorted(
            users.items(),
            key=lambda item: (self._safe_int(item[1].get("points"), 0), self._safe_int(item[1].get("total_sign_count"), 0)),
            reverse=True,
        )[:top_n]
        lines = ["积分排行"]
        for index, (user_id, user_data) in enumerate(sorted_users, start=1):
            lines.append(
                f"{index}. {self._format_user_label(user_id, group_data.get('user_names', {}))}: "
                f"{self._safe_int(user_data.get('points'), 0)} 积分，签到 {self._safe_int(user_data.get('total_sign_count'), 0)} 次"
            )
        return "\n".join(lines)

    def _format_shop(self) -> str:
        self._ensure_shop_global()
        items = self.shop_data.get("items", {})
        if not items:
            return "积分商城暂无商品"

        lines = ["积分商城"]
        for index, (name, item) in enumerate(items.items(), start=1):
            cost = self._safe_int(item.get("cost"), 0)
            stock = len(item.get("cdk_list", []) or [])
            lines.append(f"{index}. {name} - {cost} 积分，库存 {stock}")
        lines.append("发送：兑换 商品名")
        return "\n".join(lines)

    def _format_stock(self) -> str:
        self._ensure_shop_global()
        items = self.shop_data.get("items", {})
        if not items:
            return "当前没有商品"

        lines = ["商城库存"]
        for index, (name, item) in enumerate(items.items(), start=1):
            cost = self._safe_int(item.get("cost"), 0)
            stock = len(item.get("cdk_list", []) or [])
            lines.append(f"{index}. {name} - {cost} 积分，CDK {stock} 个")
        return "\n".join(lines)

    def _is_qiandao_command(self, normalized: str) -> bool:
        exact_commands = {
            "签到", "我的积分", "积分", "积分排行", "签到排行", "积分商城",
            "商城库存", "商品库存",
        }
        if normalized in exact_commands:
            return True
        return normalized.startswith(("兑换", "添加商品", "删除商品", "添加CDK", "查看CDK", "添加积分", "扣除积分"))

    def _extract_payload(self, normalized: str, command: str) -> str:
        if normalized == command:
            return ""
        return normalized[len(command):].strip()

    def _try_chat_reward(self, group_id: str, user_id: str, display_name: str) -> int:
        if not self.config.get("chat_reward_enabled", True):
            return 0

        probability = float(self.config.get("chat_reward_probability", 0.10))
        if random.random() >= probability:
            return 0

        user_data = self._ensure_user_data(group_id, user_id, display_name)
        now = time.time()
        last_reward = float(user_data.get("last_chat_reward_time", 0) or 0)
        cooldown = self._safe_int(self.config.get("chat_reward_cooldown"), 10)
        if now - last_reward < cooldown:
            return 0

        min_points = self._safe_int(self.config.get("chat_reward_min"), 1)
        max_points = self._safe_int(self.config.get("chat_reward_max"), 5)
        if max_points < min_points:
            max_points = min_points

        points = random.randint(min_points, max_points)
        user_data["points"] = self._safe_int(user_data.get("points"), 0) + points
        user_data["last_chat_reward_time"] = now
        self._save_qiandao_data()
        return points

    def _extract_mentioned_user_id(self, event: AstrMessageEvent, text: str) -> tuple[str, str]:
        """从消息事件中提取 @ 用户的 QQ 号和展示名。返回 (qq, at_display_name)。"""
        message_obj = getattr(event, "message_obj", None)
        at_name_from_segment = ""
        for attr in ["message", "messages", "raw_message", "segments"]:
            segments = getattr(message_obj, attr, None)
            if isinstance(segments, list):
                for seg in segments:
                    if isinstance(seg, dict):
                        seg_type = seg.get("type")
                        seg_data = seg.get("data", {})
                        if seg_type == "at" and isinstance(seg_data, dict):
                            qq = seg_data.get("qq") or seg_data.get("id") or seg_data.get("user_id")
                            at_name = (seg_data.get("name") or seg_data.get("display")
                                       or seg_data.get("nickname") or seg_data.get("card")
                                       or seg_data.get("text") or "")
                            if qq:
                                return str(qq), at_name
                            if at_name and not at_name_from_segment:
                                at_name_from_segment = at_name
                    # AstrBot 组件对象（非 dict）
                    elif hasattr(seg, "qq"):
                        qq = getattr(seg, "qq", None)
                        name = getattr(seg, "name", None)
                        if qq:
                            return str(qq), str(name or "")
                        if name and not at_name_from_segment:
                            at_name_from_segment = str(name)
        if "@" in text:
            import re
            match = re.search(r"@(\d{5,})", text)
            if match:
                return match.group(1), ""
        return "", at_name_from_segment

    def _parse_points_command(self, event: AstrMessageEvent, payload: str, group_id: str) -> tuple[str | None, int, str]:
        """解析 添加积分/扣除积分 指令，返回 (target_user_id, points, error_reason)。
        error_reason 为空字符串表示成功。支持 @成员、纯数字 QQ 号、群昵称/用户名。"""
        if not payload:
            return None, -1, "格式错误"

        # 1) @ 成员提取（消息段里的 at 或文本里的 @数字）
        target_user_id, at_name = self._extract_mentioned_user_id(event, payload)

        # 2) 提取积分数值
        points = -1
        points_token = ""
        tokens = payload.split()
        for part in tokens:
            part_stripped = part.strip()
            # 跳过纯数字 QQ 的 @（如 @123456），但保留 @群昵称（如 @笑傲）
            if part_stripped.startswith("@") and part_stripped[1:].isdigit():
                continue
            try:
                val = int(part_stripped)
                if val > 0:
                    points = val
                    points_token = part_stripped
            except ValueError:
                continue

        if points < 0:
            return None, -1, "未找到有效的积分数量"

        # 3) @ 提取到 QQ，直接返回
        if target_user_id:
            return target_user_id, points, ""

        # 4) 构建搜索名称：去掉积分数值，@数字QQ 跳过，@群昵称 去掉 @ 后参与匹配
        name_parts = []
        for t in tokens:
            ts = t.strip()
            if ts == points_token:
                continue
            if ts.startswith("@"):
                inner = ts[1:]
                if inner.isdigit():
                    # @纯数字 → 当作 QQ 号候选
                    if len(inner) >= 5:
                        return inner, points, ""
                    continue
                # @非数字 → 去掉 @ 作为昵称
                name_parts.append(inner)
            else:
                name_parts.append(ts)
        search_name = " ".join(name_parts).strip()

        # 5) 消息段里有 at 展示名但没有 QQ → 优先用展示名
        if not search_name and at_name:
            search_name = at_name.strip()

        if not search_name:
            return None, -1, "未指定目标成员，请使用 @成员、QQ号 或 群昵称"

        # 6) 纯数字 → 当作 QQ 号
        for part in name_parts:
            if part.isdigit() and len(part) >= 5:
                return part, points, ""

        # 7) 通过 user_names 匹配群昵称/用户名
        self._ensure_group_data(group_id)
        user_names = self.qiandao_data[group_id].get("user_names", {})
        if not user_names:
            return None, -1, f"暂无可匹配的成员数据，请使用 @成员 或 QQ号"

        # 完全匹配
        exact = {uid: name for uid, name in user_names.items() if name.strip() == search_name}
        if len(exact) == 1:
            return list(exact.keys())[0], points, ""
        if len(exact) > 1:
            return None, -1, f"找到多个同名成员「{search_name}」，请使用 @成员 或 QQ号"

        # 包含匹配
        fuzzy = {uid: name for uid, name in user_names.items()
                 if search_name in name or name in search_name}
        if len(fuzzy) == 1:
            return list(fuzzy.keys())[0], points, ""
        if len(fuzzy) > 1:
            return None, -1, f"搜索「{search_name}」匹配到 {len(fuzzy)} 位成员，请使用 @成员 或 QQ号"

        return None, -1, f"未找到成员「{search_name}」，请确认对方发过言/签到过，或使用 @成员 或 QQ号"

        # 完全匹配
        exact = {uid: name for uid, name in user_names.items() if name.strip() == search_name}
        if len(exact) == 1:
            return list(exact.keys())[0], points, ""
        if len(exact) > 1:
            return None, -1, f"找到多个同名成员「{search_name}」，请使用 @成员 或 QQ号"

        # 包含匹配
        fuzzy = {uid: name for uid, name in user_names.items()
                 if search_name in name or name in search_name}
        if len(fuzzy) == 1:
            return list(fuzzy.keys())[0], points, ""
        if len(fuzzy) > 1:
            return None, -1, f"搜索「{search_name}」匹配到 {len(fuzzy)} 位成员，请使用 @成员 或 QQ号"

        return None, -1, f"未找到成员「{search_name}」，请确认对方发过言/签到过，或使用 @成员 或 QQ号"

    async def _send_private_cdk(
        self, event: AstrMessageEvent, group_id: str, user_id: str, text: str
    ) -> bool:
        """尝试发送私聊 CDK。先走标准 FRIEND_MESSAGE，失败后尝试群临时会话。"""
        platform_id = ""
        unified_msg_origin = getattr(event, "unified_msg_origin", "")
        if unified_msg_origin:
            platform_id = str(unified_msg_origin).split(":")[0]
        if not platform_id:
            platform_id = getattr(getattr(event, "platform_meta", None), "name", "")

        # 1) 标准 FRIEND_MESSAGE
        try:
            session = MessageSession(platform_id, MessageType.FRIEND_MESSAGE, user_id)
            await self.context.send_message(
                session,
                MessageChain(chain=[Plain(text)]),
            )
            return True
        except Exception as e:
            logger.info(f"[astrbot_qiandao] 标准私聊失败，尝试群临时会话: {e}")

        # 2) 群临时会话（管理员给非好友群成员发私聊）
        try:
            bot = getattr(event, "bot", None)
            if bot is None:
                logger.info("[astrbot_qiandao] event 无 bot 属性，无法尝试群临时会话")
                return False

            if not group_id.isdigit() or not user_id.isdigit():
                return False

            gid = int(group_id)
            uid = int(user_id)

            # aiocqhttp / OneBot v11 系列
            send_private = getattr(bot, "send_private_msg", None)
            if callable(send_private):
                await send_private(user_id=uid, group_id=gid, message=text)
                logger.info("[astrbot_qiandao] 通过群临时会话发送 CDK 成功")
                return True

            # QQ Official / QQ Official Webhook 等其他平台
            call_action = getattr(bot, "call_action", None)
            if callable(call_action):
                await call_action(
                    "send_private_msg", user_id=uid, group_id=gid, message=text
                )
                logger.info("[astrbot_qiandao] 通过群临时会话 call_action 发送 CDK 成功")
                return True

            logger.info("[astrbot_qiandao] bot 无 send_private_msg 或 call_action 方法")
            return False
        except Exception as e:
            import traceback
            logger.warning(f"[astrbot_qiandao] 群临时会话发送 CDK 失败: {e}")
            logger.warning(f"[astrbot_qiandao] 详细错误:\n{traceback.format_exc()}")
            return False

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def on_group_message(self, event: AstrMessageEvent):
        try:
            message_str = (event.message_str or "").strip()
            if not message_str:
                return

            group_id = self._get_group_id(event)
            user_id = self._get_user_id(event)
            display_name = self._get_display_name(event)
            normalized = message_str.replace("/", "").strip()

            is_whitelisted_group = self._is_group_whitelisted(group_id)
            if group_id and is_whitelisted_group:
                reward = self._try_chat_reward(group_id, user_id, display_name)
                if reward > 0:
                    yield event.plain_result(f"🎉 运气不错！聊天获得了 {reward} 积分！")

            if not self._is_qiandao_command(normalized):
                return

            if not group_id:
                if is_whitelisted_group:
                    yield event.plain_result("无法获取当前群号，暂不能使用本插件")
                return

            if not is_whitelisted_group:
                yield event.plain_result("当前群未加入签到白名单")
                return

            if normalized == "签到":
                user_data = self._ensure_user_data(group_id, user_id, display_name)
                today = self._today()
                if user_data.get("last_sign_date") == today:
                    yield event.plain_result(
                        f"今天已经签到过啦！\n当前积分: {self._safe_int(user_data.get('points'), 0)}"
                    )
                    return

                points = random.randint(
                    self.config.get("sign_points_min", 1),
                    self.config.get("sign_points_max", 10),
                )
                user_data["points"] = self._safe_int(user_data.get("points"), 0) + points
                user_data["last_sign_date"] = today
                user_data["total_sign_count"] = self._safe_int(user_data.get("total_sign_count"), 0) + 1
                user_data["total_points_earned"] = self._safe_int(user_data.get("total_points_earned"), 0) + points
                self._save_qiandao_data()
                yield event.plain_result(
                    f"签到成功！获得 {points} 积分\n"
                    f"当前积分: {user_data['points']}\n"
                    f"累计签到: {user_data['total_sign_count']} 次"
                )
                return

            if normalized in {"我的积分", "积分"}:
                user_data = self._ensure_user_data(group_id, user_id, display_name)
                self._save_qiandao_data()
                yield event.plain_result(
                    f"我的积分\n"
                    f"当前积分: {self._safe_int(user_data.get('points'), 0)}\n"
                    f"累计签到: {self._safe_int(user_data.get('total_sign_count'), 0)} 次\n"
                    f"累计获得: {self._safe_int(user_data.get('total_points_earned'), 0)} 积分"
                )
                return

            if normalized in {"积分排行", "签到排行"}:
                yield event.plain_result(self._format_points_ranking(group_id))
                return

            if normalized == "积分商城":
                yield event.plain_result(self._format_shop())
                return

            if normalized.startswith("兑换"):
                item_name = self._extract_payload(normalized, "兑换")
                if not item_name:
                    yield event.plain_result("格式错误，请使用：兑换 商品名")
                    return

                self._ensure_shop_global()
                item = self.shop_data.get("items", {}).get(item_name)
                if not item:
                    yield event.plain_result(f"商品不存在：{item_name}")
                    return

                cdk_list = item.get("cdk_list", []) or []
                if not cdk_list:
                    yield event.plain_result(f"商品已售罄：{item_name}")
                    return

                user_data = self._ensure_user_data(group_id, user_id, display_name)
                cost = self._safe_int(item.get("cost"), 0)
                user_points = self._safe_int(user_data.get("points"), 0)
                if user_points < cost:
                    yield event.plain_result(f"积分不足，兑换需要 {cost} 积分，你当前有 {user_points} 积分")
                    return

                # 先随机选中 CDK，但不移除也不扣积分
                index = random.randrange(len(cdk_list))
                cdk = cdk_list[index]

                msg_text = f"您在群聊中兑换的 {item_name} CDK：\n{cdk}"
                private_sent = await self._send_private_cdk(event, group_id, user_id, msg_text)

                if not private_sent:
                    yield event.plain_result(
                        "⚠️ 私聊发送失败，请先添加机器人为好友后再试。\n"
                        "本次兑换未扣积分，CDK 未消耗。"
                    )
                    return

                # 私聊发送成功后再次确认 CDK 仍在库存中
                if index >= len(cdk_list) or cdk_list[index] != cdk:
                    yield event.plain_result("库存状态已变化，请重新兑换。未扣积分。")
                    return

                cdk_list.pop(index)
                user_data["points"] = user_points - cost
                item["cdk_list"] = cdk_list
                self._save_qiandao_data()
                self._save_shop_data()
                yield event.plain_result(
                    f"兑换成功！已扣除 {cost} 积分，CDK 已通过私聊发送，请注意查收。\n"
                    f"剩余积分: {user_data['points']}"
                )
                return

            if normalized.startswith("添加商品"):
                if not self._is_admin_or_owner(event):
                    yield event.plain_result("只有群主或管理员才能执行此操作")
                    return
                payload = self._extract_payload(normalized, "添加商品")
                if "=" not in payload:
                    yield event.plain_result("格式错误，请使用：添加商品 商品名=所需积分")
                    return
                item_name, cost_text = payload.split("=", 1)
                item_name = item_name.strip()
                cost = self._safe_int(cost_text.strip(), -1)
                if not item_name or cost < 0:
                    yield event.plain_result("商品名不能为空，所需积分必须是不小于 0 的整数")
                    return

                self._ensure_shop_global()
                items = self.shop_data.setdefault("items", {})
                if item_name not in items:
                    items[item_name] = {"cost": cost, "cdk_list": []}
                else:
                    items[item_name]["cost"] = cost
                    items[item_name].setdefault("cdk_list", [])
                self._save_shop_data()
                yield event.plain_result(f"已添加/更新商品：{item_name}，需要 {cost} 积分")
                return

            if normalized.startswith("删除商品"):
                if not self._is_admin_or_owner(event):
                    yield event.plain_result("只有群主或管理员才能执行此操作")
                    return
                item_name = self._extract_payload(normalized, "删除商品")
                if not item_name:
                    yield event.plain_result("格式错误，请使用：删除商品 商品名")
                    return

                self._ensure_shop_global()
                items = self.shop_data.setdefault("items", {})
                if item_name not in items:
                    yield event.plain_result(f"未找到商品：{item_name}")
                    return
                del items[item_name]
                self._save_shop_data()
                yield event.plain_result(f"已删除商品：{item_name}")
                return

            if normalized.startswith("添加CDK"):
                if not self._is_admin_or_owner(event):
                    yield event.plain_result("只有群主或管理员才能执行此操作")
                    return
                payload = self._extract_payload(normalized, "添加CDK")
                if "=" not in payload:
                    yield event.plain_result("格式错误，请使用：添加CDK 商品名=CDK值1\nCDK值2")
                    return
                item_name, cdk = payload.split("=", 1)
                item_name = item_name.strip()
                cdk_list = [line.strip() for line in cdk.split("\n") if line.strip()]
                if not item_name or not cdk_list:
                    yield event.plain_result("商品名和 CDK 都不能为空")
                    return

                self._ensure_shop_global()
                item = self.shop_data.setdefault("items", {}).get(item_name)
                if not item:
                    yield event.plain_result(f"商品不存在，请先添加商品：{item_name}")
                    return
                item.setdefault("cdk_list", []).extend(cdk_list)
                self._save_shop_data()
                yield event.plain_result(f"已为 {item_name} 添加 {len(cdk_list)} 个 CDK，当前库存 {len(item['cdk_list'])} 个")
                return

            if normalized.startswith("查看CDK"):
                if not self._is_admin_or_owner(event):
                    yield event.plain_result("只有群主或管理员才能执行此操作")
                    return
                item_name = self._extract_payload(normalized, "查看CDK")
                if not item_name:
                    yield event.plain_result("格式错误，请使用：查看CDK 商品名")
                    return

                self._ensure_shop_global()
                item = self.shop_data.setdefault("items", {}).get(item_name)
                if not item:
                    yield event.plain_result(f"未找到商品：{item_name}")
                    return
                cdk_list = item.get("cdk_list", []) or []
                if not cdk_list:
                    yield event.plain_result(f"{item_name} 当前没有 CDK 库存")
                    return
                lines = [f"{item_name} 的 CDK 列表"]
                lines.extend(f"{index}. {cdk}" for index, cdk in enumerate(cdk_list, start=1))
                yield event.plain_result("\n".join(lines))
                return

            if normalized in {"商城库存", "商品库存"}:
                if not self._is_admin_or_owner(event):
                    yield event.plain_result("只有群主或管理员才能执行此操作")
                    return
                yield event.plain_result(self._format_stock())
                return

            if normalized.startswith("添加积分"):
                if not self._is_admin_or_owner(event):
                    yield event.plain_result("只有群主或管理员才能执行此操作")
                    return
                payload = self._extract_payload(normalized, "添加积分")
                target_user_id, points, err = self._parse_points_command(event, payload, group_id)
                if target_user_id is None:
                    yield event.plain_result(err or "格式错误，请使用：添加积分 @成员/QQ号/群昵称 数量")
                    return

                target_data = self._ensure_user_data(group_id, target_user_id)
                target_data["points"] = self._safe_int(target_data.get("points"), 0) + points
                self._save_qiandao_data()
                target_name = self._format_user_label(target_user_id, self.qiandao_data[group_id].get("user_names", {}))
                yield event.plain_result(f"已为 {target_name} 添加 {points} 积分，当前积分: {target_data['points']}")
                return

            if normalized.startswith("扣除积分"):
                if not self._is_admin_or_owner(event):
                    yield event.plain_result("只有群主或管理员才能执行此操作")
                    return
                payload = self._extract_payload(normalized, "扣除积分")
                target_user_id, points, err = self._parse_points_command(event, payload, group_id)
                if target_user_id is None:
                    yield event.plain_result(err or "格式错误，请使用：扣除积分 @成员/QQ号/群昵称 数量")
                    return

                target_data = self._ensure_user_data(group_id, target_user_id)
                current = self._safe_int(target_data.get("points"), 0)
                if current < points:
                    yield event.plain_result(f"用户积分不足，当前只有 {current} 积分，无法扣除 {points} 积分")
                    return
                target_data["points"] = current - points
                self._save_qiandao_data()
                target_name = self._format_user_label(target_user_id, self.qiandao_data[group_id].get("user_names", {}))
                yield event.plain_result(f"已为 {target_name} 扣除 {points} 积分，剩余积分: {target_data['points']}")
                return
        except Exception as e:
            logger.error(f"[astrbot_qiandao] 处理群消息失败: {e}")
            yield event.plain_result("签到插件处理消息时发生错误，请查看日志")
