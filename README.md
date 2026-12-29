# MCUFontGen

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Bitmap font generator for microcontrollers with a heap-free C99 glyph reader, fixed or variable cells, optional C/C++ source scanning and an [AI agent skill](.agents/skills/mcufontgen/SKILL.md).

本项目代码和文档采用 [MIT 许可证](LICENSE)。第三方依赖遵循各自许可。仓库不附字体；MIT 许可不授予输入字体及其转换字库的使用或分发权。

将 TTF、OTF、TTC 转为 1bpp 单色或 2–8bpp 灰度点阵。配套的 C99 库只负责按码点找索引、按索引读取一个字形的度量和打包位图。不解码字符串、不排版、不绘制，不依赖 LCD、RTOS 或堆内存。

## 生成

Python 3.10+，安装 `python -m pip install -r requirements.txt`。示例假设已自行准备有权转换和使用的字体，仓库不附字体；分发字库时需遵守原字体许可。

```sh
python fontgen.py --font SourceHanSansSC-Regular.otf --size 24 --text "温度 0123456789" --bpp 1 --format c --name demo -o demo.h
python fontgen.py --font SourceHanSansSC-Regular.otf --size 30 --charset cjk --bpp 4 --format bin --name ext -o ext.bin --header ext_map.h
```

- `--size`：4–512 像素。`--face-index` 选择集合中的字体，默认 0。
- `--charset`：`alnum`、`ascii`（默认）、`cjk`（可打印 ASCII 加 GB2312 一级汉字）、`full`。`--text` 覆盖预设，去重并按 Unicode 排序。缺字会警告，实际索引以生成为准。
- `--bpp`：1 到 8 的任意整数（默认 1）。2–8bpp 将 0–255 灰度四舍五入到 `0..(2^bpp - 1)`，8bpp 保留原灰度。`--threshold`：单色阈值 1–255，默认 128。
- `--name` 指定 C 名称前缀，`--header` 指定外置映射头路径，默认与 BIN 同目录的 `binmap.h`。

## 可选：扫描 C/C++ 界面源码

```sh
python -m pip install -r requirements-scan.txt
python fontgen.py --font SourceHanSansSC-Regular.otf --scan ./Core/UI --scan ./include/menu.h --size 24 --bpp 4 --format bin -o ui.bin
```

`--scan` 可重复指定文件或递归目录。默认取字符串中的字符与可打印 ASCII 的并集，去重排序。`--text "℃Ω"` 会把基础集从 ASCII 换成指定字符，仍合并扫描结果。默认 UTF-8（可带 BOM），GBK 工程用 `--scan-encoding gbk`。不扫描时无需安装 Tree-sitter。

扫描 `.c`、`.h`、`.cc`、`.cpp`、`.cxx`、`.hh`、`.hpp`、`.hxx`、`.inl`，头文件用 C++ 语法。跳过注释、引入路径和字符常量，尝试提取宏定义中的字符串，不展开宏、不判断条件编译，日志也会被收录。请限定界面目录，把生成物放在扫描范围之外。非 ASCII 数字字节转义不支持，建议用 Unicode 字面量。语法恢复时请检查覆盖范围；动态文本需另行补足。

## 定长字模（可选）

```sh
python fontgen.py --font SourceHanSansSC-Regular.otf --size 14 --cell-width 16 --cell-height 16 --bpp 1 --text " 0123456789温度" --name meter --format bin -o meter.bin --header meter_map.h
```

同时指定 1–512 像素的宽高；省略两项仍为变长模式。`--size` 控制光栅化，不自动缩放。所有字形共用按所选字符上下界居中的基线，水平按原步进居中并限制在格内。字格不足报错，不截断笔画。字符集改变可能改变基线，空格也占完整一格。返回 `left=0`、`top=ascent`、`advance=字格宽度`。

- 定长 BIN 是**纯位图**，无 XFG1 头和详情表。每字 `((宽*bpp+7)//8)*高` 字节，字库内偏移为序号乘每字字节。示例每字 32 B。映射头给出 `METER_CELL_WIDTH`、`METER_CELL_HEIGHT`、`METER_STRIDE`、`METER_GLYPH_BYTES`。外置索引每字 2 B，内置 C 索引每字 4 B。
- 沿用下面的两个接口，查索引和查询定长度量不访问外存，完整定长字模仅调用一次读取回调。调用方复用独占缓冲区，避免在小栈分配大数组。不要混用旧版结构体与新版库，升级后全量重编。仅在 `MFG_OK` 或 `MFG_SPACE` 时使用度量。
- AI 生成流程见 [.agents/skills/mcufontgen/SKILL.md](.agents/skills/mcufontgen/SKILL.md)。以本仓库为工程根加载项目技能，或让 Agent 直接读取该文件。

## 按索引取字模

编译 `mcu_font.c`，将 `mcu_font.h` 所在目录加入包含路径。生成头内的数组为 `static const`，建议只在一个 C 文件包含。旧版依赖 LCD 的头文件需要重新生成。

```c
#include "demo.h"

int get_temperature_symbol(uint8_t *buf, size_t capacity, mfg_glyph_t *g)
{
    uint32_t index;
    int rc = mfg_find_index(&demo_font, 0x6E29u, &index); /* 温 */
    if (rc != MFG_OK) return rc;
    return mfg_get_glyph(&demo_font, index, g, buf, capacity);
}
```

已有字形序号（从 0 开始）直接用 `mfg_get_glyph`，无需查码点。序号只对当前字库有效。传 `NULL, 0` 只读度量；所需字节数为 `(uint32_t)g->stride * g->height`。缓冲区过小返回 `MFG_SPACE`，仍提供度量且不写缓冲区。空格可能只有 `advance`，没有位图。查不到返回 `MFG_MISSING`，不自动替换。非法序号或格式返回 `MFG_INVALID`，外部读取失败返回 `MFG_IO`，此时不要使用缓冲区内容。

`width`、`height` 是像素尺寸，`left`、`top` 是相对笔位置和基线的偏移，`advance` 是水平步进。位图逐行存放，每行 `(width * bpp + 7) / 8` 字节。每行从最高位开始，像素高位在前，可跨字节，行尾低位补零。例如 3bpp 的三个像素 `[7, 0, 5]` 打包为 `11100010 10000000`。返回原始打包数据，不展开像素。

## 外置存储

```c
#include "ext_map.h"
/* 应用提供实现：从 BIN 文件起点偏移 offset 处读满 len 字节，成功返回 0。 */
extern int read_bin(void *context, uint32_t offset, uint8_t *dst, uint32_t len);
static const mfg_font_t external = EXT_FONT_INIT(read_bin, NULL);
```

将上例 `&demo_font` 换为 `&external` 即可。存储驱动负责检查实际存储边界和加上分区基址。索引采用 16 位 Unicode 码点（仅 BMP）；补充平面字符请用 C 模式。查索引不访问外存。变长外置模式每个非空字形读取一次 16 字节详情和一次位图，不缓存整库。

XFG1 小端布局：32 字节文件头 → 每字形 16 字节详情（位图区相对偏移 u32、宽高 u16、left/top i16、advance/stride u16）→ 位图区。码点数组只在映射头内。库按生成的映射头定位，不校验文件身份；部署时须确保 BIN 与映射头来自同一次生成。
