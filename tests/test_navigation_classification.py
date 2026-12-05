"""Content-level navigation classification, independent of research orchestration."""

from src.web.link_discovery import looks_like_navigation


#: The real reader collapses whitespace, so this mirrors an extracted version/index page.
TOC_TEXT = "PostgreSQL 18 发布 文档 支持的版本: 18 / 17 / 16 / 15 / 14 / 13 / 12 / 11 / 10"
PROSE_TEXT = (
    "多版本并发控制让每个事务看到一致的快照，因此读操作不会阻塞写操作，写操作也不会阻塞读"
    "操作；PostgreSQL 通过保留旧版本行来实现这一点。" * 3
)


def test_looks_like_navigation_distinguishes_index_from_prose():
    assert looks_like_navigation(TOC_TEXT) is True
    assert looks_like_navigation(PROSE_TEXT) is False
    assert looks_like_navigation("") is False
    # a long mechanism page is never an index, even with separators
    assert looks_like_navigation(PROSE_TEXT * 10) is False
    # prose that merely mentions a version once is not navigation
    assert looks_like_navigation("PostgreSQL 17 引入了改进，并保持了兼容性。") is False


def test_short_numbered_guides_are_not_navigation():
    assert looks_like_navigation(
        "第1步 打开设置 第2步 选择语言 第3步 保存 第4步 重启 第5步 完成") is False
    assert looks_like_navigation("步骤 1 2 3 4 5 6 7 8") is False
