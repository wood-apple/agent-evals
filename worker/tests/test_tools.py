from evals.sandbox import Sandbox
from evals.tools import LIST_FILES, READ_FILE, WRITE_FILE


def test_read_file_returns_contents():
    with Sandbox.create({"notes.txt": "hello"}) as box:
        assert READ_FILE.run(box, {"path": "notes.txt"}) == "hello"


def test_write_file_saves_and_confirms():
    with Sandbox.create({}) as box:
        result = WRITE_FILE.run(box, {"path": "out.txt", "content": "abc"})

        assert box.read("out.txt") == "abc"
        assert result == "Wrote 3 characters to out.txt"


def test_list_files_says_when_empty():
    with Sandbox.create({}) as box:
        assert LIST_FILES.run(box, {}) == "(no files)"


def test_schema_has_the_openai_tool_shape():
    schema = WRITE_FILE.schema()

    assert schema["type"] == "function"
    assert schema["function"]["name"] == "write_file"
    assert schema["function"]["parameters"]["required"] == ["path", "content"]
