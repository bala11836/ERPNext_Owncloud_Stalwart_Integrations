"""For test_outside_access.py: the full name of every function that the sources open to a browser."""
import ast


def call_names(sources):
    """'app.module.function' of every function with @frappe.whitelist, also inside a class."""
    found = set()
    for source in sources:
        # The folder that holds the packages: that of an app's own source is its package.
        base = source.parent if (source / '__init__.py').exists() else source
        for path in source.rglob('*.py'):
            text = path.read_text(encoding='utf-8', errors='replace')
            if 'whitelist' not in text:
                continue
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            module = '.'.join(path.relative_to(base).with_suffix('').parts)
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and any('whitelist' in ast.unparse(each) for each in node.decorator_list):
                    found.add(f'{module}.{node.name}')
    return found
