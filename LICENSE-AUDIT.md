# 发布许可审计 / License audit

审计日期：2026-12-10。对象为本仓库随 GitHub Pages 自托管分发的运行时。保留原有的项目署名和原始第三方许可；没有替项目作者选择项目级开源许可。

## 1. 发行物一致性

从 npm 官方注册表下载原始 tarball，与仓库实际文件逐字节比较，全部一致：

- https://registry.npmjs.org/pyodide/-/pyodide-0.27.7.tgz — pyodide.js、pyodide.asm.js、pyodide.asm.wasm、python_stdlib.zip、pyodide-lock.json。
- https://registry.npmjs.org/cadical-wasm/-/cadical-wasm-0.1.2.tgz — cadical.js、cadical.wasm、index.js、options.generated.js、package.json。
- Pyodide 及 CPython 的原许可，cadical-wasm 及 CaDiCaL 的原许可，也与对应版本官方原文一致。

## 2. 实际义务和此次补齐

* MPL-2.0 §3.2：分发可执行形式时，须向接收者告知如何取得对应受保护源码。增加公开的第三方声明页，提供 Pyodide 0.27.7、hiwire 精确 commit 源码；项目并未修改其发行物，不因此把独立求解器代码变为 MPL。Pyodide 对 CPython 的上游修改简述与补丁链接一并提供（PSF §3）。
* MIT、BSD/NCSA、Apache-2.0 等：redistribution 条款要求保留相应版权及许可文本。不能只保留最外层包的许可证。此前缺少的上游许可证现保存于 docs/licenses/，网页可直接访问。

| 证据 | 发现与措施 |
|---|---|
| Pyodide 0.27.7 的 js source map | 明确包含 StackFrame、error-stack-parser，附 Pyodide 仓库内原许可；两个项目的许可文相同。 |
| Pyodide cpython/Makefile、Makefile.envs、cpython/Setup.local | Emscripten 3.1.58、CPython 3.12.7，静态 libffi（f08493d249d2067c8b3207ba46693dd858f95db3）、hiwire（6a1e67280a15d929ebeceee54a6358c9c8d5f697）、libc++，启用 USE_ZLIB、USE_BZIP2、LZ4。 |
| Emscripten 3.1.58 ports | zlib 1.2.13、bzip2 1.0.6；MiniLZ4 是 third_party/mini-lz4.js（基于 Pierre Curto 的 MIT 代码），不是擅自假设的原生 lz4 版本。 |
| CPython 3.12.7 Doc/license.rst 与构建脚本 | 补完整内嵌软件声明（包括 Mersenne Twister、expat、libmpdec、SipHash、asyncio 等），另附 expat、HACL*、KaRaMeL 及 Apache 2.0 许可。CPython 的清单包含一些未构建的可选组件，保留整份，不声称全部都链接。 |
| cadical-wasm 0.1.2 npm gitHead 5c335dde6271721944dc688248dbf9b4d17dd449 | 确认对应源码、构建脚本和 CaDiCaL rel-3.0.1；构建以 NCONTRIB 排除 contrib，因此该目录额外许可不作为已分发代码的许可。 |
| Cadical glue 顶部 banner | emcc 6.0.5-git，补 Emscripten 6.0.5 标签的 license/AUTHORS、musl 及 LLVM 运行时许可证；未取得构建工具链精确 git 提交，不将标签声称为精确二进制来源。 |

Emscripten 3.1.58 及 6.0.5 的 libc++、libc++abi、compiler-rt 许可逐个从对应标签取得。Pyodide WASM 内可见 LLVM commit 0a8cd1ed1f4f35905df318015b0dbcb69d81d7c2，附该 commit 的许可证。原文链接索引：docs/licenses/sources.json。

## 3. 项目原创部分

未分发 pzplus 题库数据，仅展示《定式之间 II》自构样例与自编测试。puzz.link/pzplus 格式导入是函数性格式兼容，按三进制数学解码实现并保留参考来源，不打包其实现代码。已直接核对上游 genericDecodeTriple 与项目 parsePuzzlink：原实现是通过 set_func 回调修改 pzpr 内部棋盘，项目实现通过独立 URL 校验、三进制数组构造、补位验证返回文本行；保守附上 pzprjs 原 MIT 许可与两位版权人，不将题库授权与代码授权混同。棋子、图形及字体无外部素材文件。

Pyodide lock 文件列出的可选 PyPI 包不等于本仓库分发这些包；未附它们的 wheel。本项目运行无需下载它们。Z3 仅为可选本地开发测试依赖。

## 4. 边界

已进行官方发行物字节比对、主要构建依赖审计及原许可补全；没有做完整二进制反编译或独立可复现 WASM 重建，无法断言不存在任何其他传递代码或每个司法辖区的全部版权/专利风险。CPython 上游自己的内嵌许可清单也注明为非穷尽清单。此审计不构成法律意见。

所有下载的上游原始源码包只用于审计，不纳入本项目。运行时逻辑与旧发布包相同。

## 5. SHA-256（与 npm 发行物相同）

```text
b4cb23a53aba19c221659b9fb40a2f18281d685691dc06647fb0afd0681baf98  docs/runtime/pyodide.js
6b4c90de5b7172873f04f21884d0e9d2274e305fe32116558fe3e4fbe3618d51  docs/runtime/pyodide.asm.js
a50dd1843f805a0b7c45b61037ee0d7b26dfe85efe0e18ef95a34ad24e401f5f  docs/runtime/pyodide.asm.wasm
16611534726e5d8ac2bd8f926410b2dcb8d6f49aa24913463533b457a2115c16  docs/runtime/python_stdlib.zip
9c45b916001a750f4102fc287494f3eab215909c7535c626a20db80fd6333e2c  docs/runtime/pyodide-lock.json
be0fb76b5b78ba7e6908b3bbf429496aad0b2ddf7a23c1e4010e61c3144059d1  docs/vendor/cadical/cadical.js
1d0c7ec32ed08576b10383e1b45e30cac6216a8fe2bee8d7ac5e43aef1236e3e  docs/vendor/cadical/cadical.wasm
e91ba20a9f594fdde900243c40a2450fdc8dd0b93b8a14ca8b9dfb9ae28dae62  docs/vendor/cadical/index.js
a369b5fa907b65f62c1922ecb42d40e2d62e8d7a7a297e388deccbee49c19af3  docs/vendor/cadical/options.generated.js
047ce9e42f426112d2da1fcbbc83c4bed7ba2f233ffe7b4bd1ef6e9a061719ca  docs/vendor/cadical/package.json
```

## 6. 2026-12-11 二次深入复核

- 上一份 ZIP 的所有文件逐字节与工作目录核对一致。再次验证两份 npm tarball 的 SHA-1 及 SHA-512 SRI 与 npm 版本登记元数据完全一致。Pyodide npm gitHead 为 `8250fdc3dc7bfd587fd8f4cc267e173095c58445`，官方 0.27.7 annotated tag 解引用后也是该 commit，因此将源码获取页改为不可变 commit 链接。
- 直接检查 `python_stdlib.zip` 的 554 个条目/目录：逐个搜索 Python 源码版权、许可及 supporting documentation 条款。额外复制 optparse、platform、logging、tarfile、ElementTree 系列、wsgiref.validate、robotparser 等自身声明；tomllib 文件有 SPDX MIT 及 Taneli Hukkinen 版权，另附 Tomli MIT 文本。robotparser 明确双许可，选 PSF 而非 GPLv2；wsgiref.validate 选 Apache-2.0。
- 下载并检查 CPython 3.12.7 全部源码中的 C 许可头；结合 WASM 内容查到 PyInit_unicodedata、PyInit__locale、PyInit__decimal、PyInit__blake2 等模块符号。补入 Unicode string type、getopt、dynamic_annotations、locale、decimal、SRE 和 BLAKE2/CC0 等原始声明。不存在 PyInit__sqlite3、PyInit_syslog、PyInit__curses、PyInit__winapi 字符串；不据此声称绝对未链接，仅避免无依据地说上述模块实际启用。
- Unicode database: CPython 的 Tools/unicode/makeunicodedata.py 使用 UCD 15.0.0 并保留旧 3.2 兼容数据；WASM 可见 PyInit_unicodedata 和 15.0.0。增加 UCD 15.0.0 官方 ReadMe、同年代 Unicode 2022 许可正文（从 ICU 72.1 LICENSE 首段取得，**并不意味着 ICU 被分发**）、现行 Unicode 许可及历史 Unicode-DFS-2016 版本作为保守声明。
- ZIP 可见项目文件没有外部字体/图片/音视频，不含 Git 元数据、API token、外部谜题库或站点 ID。前端仅使用同源 fetch、本地存储和用户输入链接的离线解码，无主动发送题面给第三方的代码路径。此为源代码路径审查，不是完整安全审计。
- 注意：上一轮审计不是穷尽；本轮确实找到了应追加的声明。不可仅依据 npm 官方包发布便推定下游合规。无法证明 CaDiCaL 的 Emscripten 6.0.5-git 精确工具链 commit，也未对 WASM 逐指令反编译/重建；保留该限制，不给绝对法律保证。
