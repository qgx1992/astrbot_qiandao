# astrbot_qiandao

<div align="center">

**AstrBot 插件：QQ群签到积分 + 积分商城兑换 CDK**

![AstrBot](https://img.shields.io/badge/AstrBot-%3E%3D4.16-blue)
![Version](https://img.shields.io/badge/version-1.0.0-green)
![License](https://img.shields.io/badge/license-MIT-orange)

</div>

---

## 功能

- 每日群签到，随机获得积分
- 查询个人积分、累计签到次数、累计获得积分
- 群内积分排行
- 积分商城展示全局商品、所需积分和剩余库存，所有群共用同一套商品与 CDK
- 使用积分兑换 CDK，兑换成功后优先通过私聊发送 CDK
- 群主/管理员维护商品与 CDK 库存
- 群主/管理员可手动添加或扣除成员积分
- 群聊消息随机触发积分奖励（可配置概率、范围、冷却时间）
- 支持群白名单，仅指定群启用插件功能

## 可用指令

普通成员可用：

- `签到`
- `我的积分`
- `积分`
- `积分排行`
- `签到排行`
- `积分商城`
- `兑换 商品名`

群主/管理员可用：

- `添加商品 商品名=所需积分`
- `删除商品 商品名`
- `添加CDK 商品名=CDK值1`，多个 CDK 可继续换行输入
- `查看CDK 商品名`
- `商城库存`
- `商品库存`

群主/管理员可用：

- `添加积分 @成员/QQ号/群昵称 数量`
- `扣除积分 @成员/QQ号/群昵称 数量`

说明：
- 不需要命令前缀，直接发中文即可。
- 也兼容带 `/` 的写法，例如 `/签到`。
- 批量添加 CDK 示例：`添加CDK 月卡=CDK-A001` 后继续换行输入 `CDK-A002`、`CDK-A003`。
- 积分调整限群主/管理员使用，例如：`添加积分 @笑傲 50`、`添加积分 123456 50`、`扣除积分 小明 20`。
- CDK 兑换成功后优先通过私聊发送；若为非好友关系，机器人会尝试群临时会话发送（需机器人为群管理员）。发送失败时不会扣积分和消耗 CDK。
- `查看CDK` 仅群主/管理员可用，请避免在群内泄露库存 CDK。

## 插件配置

本插件已接入 AstrBot 标准配置 schema。安装后可在插件页面直接看到配置项。

当前可配置项：

- `group_whitelist`：允许插件生效的群号列表，留空表示所有群生效
- `sign_points_min`：签到随机积分下限，默认 `1`
- `sign_points_max`：签到随机积分上限，默认 `10`
- `daily_reset_time`：每日签到重置时间，格式 `HH:MM`，默认 `00:00`
- `chat_reward_enabled`：开启聊天随机积分奖励，默认 `true`
- `chat_reward_probability`：每条消息触发奖励的概率，范围 `0.0` ~ `1.0`，默认 `0.10`（10%）
- `chat_reward_min`：随机奖励最小积分，默认 `1`
- `chat_reward_max`：随机奖励最大积分，默认 `5`
- `chat_reward_cooldown`：同一用户两次奖励之间的冷却时间（秒），默认 `10`

可在 `config.json` 中配置：

```json
{
  "group_whitelist": ["123456789", "987654321"],
  "sign_points_min": 1,
  "sign_points_max": 10,
  "daily_reset_time": "00:00",
  "chat_reward_enabled": true,
  "chat_reward_probability": 0.10,
  "chat_reward_min": 1,
  "chat_reward_max": 5,
  "chat_reward_cooldown": 10
}
```

注意：
- 非白名单群发送相关命令时，会提示：`当前群未加入签到白名单`
- `sign_points_max` 小于 `sign_points_min` 时，会自动修正为最小值
- `chat_reward_max` 小于 `chat_reward_min` 时，会自动修正为最小值
- 聊天随机奖励会记录在 `qiandao_data.json` 中，并受 `chat_reward_cooldown` 限制防刷
- 修改配置后建议重载插件或重启 AstrBot

## 数据文件

插件运行时会在 AstrBot 插件数据目录中生成以下文件：

| 文件 | 说明 |
|------|------|
| `qiandao_data.json` | 群签到、积分和用户显示名数据 |
| `shop_data.json` | 全局商城商品、积分价格和 CDK 库存数据，所有群共用 |

这些数据文件已在 `.gitignore` 中排除，不会上传到 GitHub。

## 安装

### 通过 GitHub 安装

```bash
# 克隆仓库
git clone https://github.com/qgx1992/astrbot_qiandao.git

# 将插件目录复制到 AstrBot 的插件目录
cp -r astrbot_qiandao <AstrBot目录>/addons/
```

AstrBot 上传安装时，请使用 **flat** 结构 zip（zip 根目录直接包含插件文件）。
如果无法覆盖安装，请先卸载旧版本，再安装新版本。

## 开发

```bash
# 语法检查
python -m py_compile main.py __init__.py
```

## License

MIT
