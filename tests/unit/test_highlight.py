from cyc.tools.highlight import analyze_source


def _tokens_by_position(result):
    return {
        (token["line"], token["column"], token["text"]): token
        for token in result["tokens"]
    }


def test_from_builtin_module_import_function_highlights_import_and_use():
    result = analyze_source(
        "from time import time\nprint(time())\n",
        filename="snippet.cy",
        files=[{
            "path": "snippet.cy",
            "source": "from time import time\nprint(time())\n",
            "isEntry": True,
        }],
    )

    tokens = _tokens_by_position(result)

    assert tokens[(1, 5, "time")]["type"] == "module"
    assert tokens[(1, 17, "time")]["type"] == "function"
    assert tokens[(1, 17, "time")]["modifiers"] == ["import"]
    assert tokens[(2, 6, "time")]["type"] == "function"
