import importlib.util
from pathlib import Path
import tempfile
import unittest


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in
                         ('tree_sitter', 'tree_sitter_c', 'tree_sitter_cpp')), 'optional scan dependencies')
class ScanTest(unittest.TestCase):
    def setUp(self):
        from mfg.source_scan import scan_sources
        self.scan = scan_sources
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_sources(self):
        (self.root / 'ui.c').write_text(r'''// "跳过"
#include "不要.h"
/* "注释" */
#define LABEL "菜单" // "忽略"
#define MSG(x) call(x, "提示")
const char *labels[] = {"温" /* "排除" */ "度", "温", "\u7535\n\""};
void f(){ show("https://例"); }
''', encoding='utf-8-sig')
        sub = self.root / 'sub'
        sub.mkdir()
        header = sub / '界面.hpp'
        header.write_text('auto a = u8"设置"; auto b = R"tag(/*保留*/)tag";', encoding='utf-8')
        (sub / 'ignore.txt').write_text('"不要"', encoding='utf-8')
        self.assertEqual(self.scan([self.root, header]), (set('菜单提示温度电\n"https://例设置/*保留*/'), 2))

    def test_encoding(self):
        file = self.root / 'ui.c'
        file.write_text('char *a = "电压";', encoding='gbk')
        self.assertEqual(self.scan([file], 'gbk'), (set('电压'), 1))
        with self.assertRaisesRegex(ValueError, 'scan-encoding'):
            self.scan([file])

    def test_no_files(self):
        with self.assertRaises(ValueError):
            self.scan([self.root])
