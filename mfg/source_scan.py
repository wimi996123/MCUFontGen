"""Optional C/C++ source scan. No compiler or project configuration required."""
from pathlib import Path
import sys

from tree_sitter import Language, Parser
import tree_sitter_c
import tree_sitter_cpp

EXTENSIONS = {'.c', '.h', '.cpp', '.cc', '.cxx', '.hpp', '.hh', '.hxx', '.inl'}
SIMPLE = dict(zip('abfnrtv', '\a\b\f\n\r\t\v'))


def literal(node):
    # Tree-sitter separates escapes from normal text and raw string delimiters.
    for part in node.named_children:
        value = part.text.decode('utf-8')
        if part.type in ('string_content', 'raw_string_content'):
            yield value
        elif part.type == 'escape_sequence':
            esc = value[1:]
            if esc.startswith(('u', 'U')):
                yield chr(int(esc[1:], 16))
            elif esc.startswith('x') or esc[:1].isdigit():
                number = int(esc[1:], 16) if esc.startswith('x') else int(esc, 8)
                if number > 127:
                    raise ValueError('non-ASCII byte escape: use literal Unicode or a Unicode escape')
                yield chr(number)
            elif esc not in ('\n', '\r\n'):
                yield SIMPLE.get(esc, esc)


def extract(parser, data, path):
    root = parser.parse(data).root_node
    if root.has_error:
        print(f'warning: {path}: syntax recovery used; check character coverage', file=sys.stderr)
    pending = [root]
    chars = set()
    while pending:
        node = pending.pop()
        if node.type in ('comment', 'preproc_include', 'char_literal'):
            continue
        if node.type in ('string_literal', 'raw_string_literal'):
            try:
                chars.update(''.join(literal(node)))
            except (ValueError, OverflowError) as exc:
                raise ValueError(f'{path}:{node.start_point.row + 1}: {exc}') from exc
        elif node.type in ('preproc_def', 'preproc_function_def'):
            # Macro bodies are opaque preproc_arg nodes. Parse them as expressions.
            body = node.child_by_field_name('value')
            if body and b'"' in body.text:
                wrapped = b'void f(){(' + body.text + b'\n);}'
                pending.append(parser.parse(wrapped).root_node)
        else:
            pending.extend(node.named_children)
    return chars


def scan_sources(paths, encoding='utf-8-sig'):
    files = set()
    for item in paths:
        path = Path(item)
        candidates = path.rglob('*') if path.is_dir() else [path]
        found = {p.resolve() for p in candidates if p.suffix.lower() in EXTENSIONS and p.is_file()}
        if not found:
            raise ValueError(f'no C/C++ source files: {path}')
        files.update(found)
    c = Parser(Language(tree_sitter_c.language()))
    cpp = Parser(Language(tree_sitter_cpp.language()))
    chars = set()
    for path in sorted(files):
        try:
            data = path.read_text(encoding=encoding).encode('utf-8')
        except UnicodeError as exc:
            raise ValueError(f'{path}: {exc}; check --scan-encoding') from exc
        chars.update(extract(c if path.suffix == '.c' else cpp, data, path))
    return chars, len(files)
