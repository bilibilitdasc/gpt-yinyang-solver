# Credits / 致谢

## 项目与例题

- 矩阵群（MatrixGroup）：项目设计、研究目标、规则分级、测试反馈及《定式之间 II》例题的构思与构造。
- ChatGPT / Codex：协作研究、算法实现、定式枚举与校验、网页开发及测试。
- 阴阳（Yin-Yang）是既有纸笔谜题类型，并非本项目发明；未核实首创者，故不擅自署名。
- 普通定式和出口连通性定式表是本项目有限窗口枚举研究所得。围棋角部以传统围棋定式为素材，不打包外部围棋棋谱或教材。
- 发布版本唯一内置展示题为《定式之间 II》80 子重制版；移除原测试中的两道 pzplus 首页题及旧版例题副本。其他测试为合成测试，不冒称外部题目原创。
- 视觉素材由 HTML/CSS 绘制，不打包外部图片或字体。

## 格式参考

感谢 Kobayashi, Daisuke (sabo2)、Vollmert, Robert 及 [pzprjs 贡献者](https://github.com/robx/pzprjs)、[puzz.link](https://puzz.link/) 和 [pzplus](https://pzplus.tck.mn/) 提供开放可访问的纸笔谜题工具与链接格式。本项目独立实现 Yin-Yang 三进制盘面解码；参考 [题型定义](https://github.com/robx/pzprjs/blob/main/src/variety/yinyang.js) 和 [圆点编码](https://github.com/robx/pzprjs/blob/main/src/variety-common/Encode.js)。不转载其题库，不宣称官方合作。作为格式参考的 [pzprjs MIT 原署名与许可](docs/licenses/pzprjs-reference-LICENSE.txt) 亦保守保留。

## 随包分发的第三方软件

| 组件及版本 | 贡献者与许可 | 对应源码/发布 |
| --- | --- | --- |
| Pyodide 0.27.7 | Pyodide contributors，MPL-2.0；[原许可](docs/runtime/LICENSE-Pyodide.txt) | [源码及发行](https://github.com/pyodide/pyodide/releases/tag/0.27.7) |
| CPython 3.12.7 | Python Software Foundation 及贡献者；[完整许可及历史声明](docs/runtime/LICENSE-Python.txt) | [源码发行](https://www.python.org/downloads/release/python-3127/) |
| cadical-wasm 0.1.2 | David Greenspan；[MIT](docs/vendor/cadical/LICENSE-wrapper.txt) | [源码仓库](https://github.com/dgreensp/cadical-wasm)、[对应 npm 包](https://registry.npmjs.org/cadical-wasm/-/cadical-wasm-0.1.2.tgz) |
| CaDiCaL rel-3.0.1 | Armin Biere、Mathias Fleury、Nils Froleyks、Katalin Fazekas、Florian Pollitt、Tobias Faller；[MIT 及完整原署名](docs/vendor/cadical/LICENSE-CaDiCaL.txt) | [对应源码](https://github.com/arminbiere/cadical/tree/rel-3.0.1) |

发布的 Pyodide 与 cadical-wasm 运行时已逐字节核对官方 npm 发行包，未修改。静态链接、Unicode 数据及 CPython 标准库和原生模块的许可原文、源码入口及 Python 补丁说明见 [完整第三方声明](docs/licenses/index.html)；核验范围、哈希及未决限制见 [LICENSE-AUDIT.md](LICENSE-AUDIT.md)。MPL-2.0 组件的对应源代码可从声明页的版本固定链接免费取得。

独立测试可选 Z3（[源码及 MIT 许可](https://github.com/Z3Prover/z3)），不在发布包中附带其二进制或 Python wheel。

## 项目许可

本文件不是对本项目原创代码和数据的再许可。项目作者尚未指定项目级许可证；保留各第三方组件原许可证及声明。
