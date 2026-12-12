# 阴阳求解器 / Yin-Yang Solver

矩阵群（MatrixGroup）设计，与 ChatGPT / Codex 共同研究、实现和测试的浏览器端阴阳求解器与逻辑评分器。

## 功能

- 录入、TXT / JSON 导入导出，兼容 puzz.link / pzplus 阴阳题目链接。
- 快速求解、验证唯一性、有限枚举；多解时可查看两解差异。
- 基础推理、有限定式查表、局部窗口、连通性、同异色关系、界面推理及单层双向试探。
- 逻辑评分和逐步回放，区分前提、结论、关系及试探分支。
- 默认示例为原创《定式之间 II》80 子重制版。

黑白各自必须正交连成一片，禁止同色 2×2。支持 2–40 行、2–40 列；大盘面计算可能耗时。超时不代表无解。

## GitHub Pages 部署

1. 新建 GitHub 仓库，将本包解压后的文件与目录上传至 main 分支（保留 docs/.nojekyll）。
2. Settings → Pages → Build and deployment → Deploy from a branch。
3. 选择 main 和 /docs，Save。无需安装 npm 包、运行构建命令或配置服务器。

本地预览：在项目根目录运行 `python -m http.server 8000 --directory docs`，访问 `http://localhost:8000/`。不要直接用 file:// 打开。首次加载 WebAssembly 运行时需要下载约 15 MB。同站文件自托管，无运行时 CDN 或 AI API 依赖。

## 求解与评分

Web Worker 通过 Pyodide 0.27.7 执行 Python v4 引擎。唯一性判定默认先进行 600 ms 无分支基础推理，卡住再调用 CaDiCaL WASM SAT 后端，核验见证及连通性、排除首解。只有证明唯一后才对原题评分（使用此判定路径时）。SAT 单独证明唯一不影响评分；搜索不能冒充逻辑步骤。

| 等级 | 技术规则 |
| --- | --- |
| 1 | 直接 2×2、单出口、仅依据棋子颜色的连通性 |
| 2 | 整盘边界推理 |
| 3 | 4–5 子定式 |
| 4 | 6 子定式 |
| 5 | 局部窗口枚举 |
| 6 | 出口连通性定式与同异色关系 |
| 7 | 界面闭环及高级界面推理 |
| 8 | 单层双向试探（分支内不递归试探） |

若最高使用等级为 L、该等级应用次数为 H，则技术评分为 L + 0.1 × min(9, ceil(log2(H + 1)))。实际依赖递归回溯时不评分；评分并未进行人类难度标定。普通定式表与出口定式表的枚举范围、核验条件请见相应 JSON 的元数据，不主张无界完备性。

## 测试

Node.js 18+、Python 3.10+；在项目根目录运行 `node --test tests/*.test.mjs`。另外可安装 `z3-solver`，运行 `python tests/test_browser_cnf.py` 进行独立 CNF 对照。z3 仅用于本地测试和命令行备用路径，不随网页分发，不是浏览器运行依赖。

公开包内不含 pzplus 题库题面，测试使用原创或程序构造的盘面与合成推理日志。

## Credits

详见 [CREDITS.md](CREDITS.md)、[网页致谢](docs/credits.html)、[第三方许可及源码获取](docs/licenses/index.html) 与 [许可审计](LICENSE-AUDIT.md)。本项目源代码尚未指定开放源代码许可；第三方组件仍按各自原许可证分发。若希望他人自由复制、修改和再发布本项目，请由项目作者明确选择许可证。
