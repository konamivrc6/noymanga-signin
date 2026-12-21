# NoyAcg 每日签到脚本

给 noymanga.com 用的每日签到脚本。登录后调用站点的签到接口（`/api/v4/signin/sign`），和网页上点「每日签到」按钮是同一回事。

只依赖 Python 标准库（3.8+ 均可，本机 3.14），不需要装任何第三方包。

## 使用

1. 把 `config.ini.example` 复制为 `config.ini`，把 `user` 和 `pass` 换成你的账号密码（用户名或邮箱都行，网页登录框就是这么写的）。
2. 双击 `run.cmd`，或者在命令行执行 `python noy_signin.py`。
3. 输出会同时写进 `signin.log`。

常用命令：

- `python noy_signin.py` —— 检查并签到。
- `python noy_signin.py --status` —— 只查看今日签到状态，不执行签到。

## 文件

- `noy_signin.py` —— 主脚本。
- `config.ini` —— 账号密码配置，**不要外传**（已加入 `.gitignore`）。
- `config.ini.example` —— 配置模板，仓库里只提交这一份。
- `cookies.txt` —— 登录后自动保存的会话 Cookie，用来避免每天重新登录把浏览器会话顶掉。删掉不影响使用，下次运行会自动重新登录生成。
- `signin.log` —— 每次运行的记录。
- `run.cmd` —— 双击入口，跑完会停住等你看结果。

## 说明

- 签到日按服务器时区计算，脚本不需要关心本地时间，哪天跑都行。
- 网页端的积分规则：连续签到每满 7 天的那次给 2 分，其余每次 1 分；脚本按同样规则算「本次获得」并展示，实际到账以站点为准。
- 如果某天想重置登录态，删掉 `cookies.txt` 即可。
- 站点在 Cloudflare 后面，纯 API 请求目前没有验证码；如果以后改版加了校验，脚本会报错并写进日志，需要再调整代码。

## 许可

MIT License，详见 [LICENSE](LICENSE)。
