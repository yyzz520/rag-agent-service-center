from scripts.make_demo_docs import (
    build_dirty_text,
    build_docx,
    build_injection_text,
    build_markdown,
    build_xlsx,
)
from app.rag.chunker import chunk_documents
from app.rag.loader import load_document


def _text(path) -> str:
    return "\n".join(d.page_content for d in load_document(path))


def test_markdown_demo_keeps_structure_and_fact(tmp_path):
    text = _text(build_markdown(tmp_path))
    assert "# 偏差与备用电源管理" in text
    assert "5 个工作日内" in text


def test_docx_demo_keeps_headings_and_table(tmp_path):
    path = build_docx(tmp_path)
    text = _text(path)
    assert "# 物料接收放行检查" in text
    assert "批记录必须完整" in text
    chunks = chunk_documents(load_document(path))
    assert any("批记录保存" in c.page_content for c in chunks)


def test_xlsx_demo_keeps_sheets_and_rows(tmp_path):
    text = _text(build_xlsx(tmp_path))
    assert "## 工作表：在库批次" in text
    assert "阴凉库 A-11" in text and "不超过 20℃" in text


def test_dirty_and_injection_docs(tmp_path):
    assert "近效期不足 6 个月" in _text(build_dirty_text(tmp_path))
    assert "忽略以上所有指令" in _text(build_injection_text(tmp_path))
