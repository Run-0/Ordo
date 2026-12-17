from app.rag.chunker import (
    build_or_tsquery,
    build_parent_child_chunks,
    is_heading_line,
    tokenize_chinese,
)


def test_is_heading_line_recognizes_markdown_and_chinese_sections():
    assert is_heading_line("# 第一讲 微积分基础")
    assert is_heading_line("## 2. 分部积分法")
    assert is_heading_line("第一章 极限与连续")
    assert is_heading_line("一、核心思想")
    assert is_heading_line("【常见误区】")
    assert not is_heading_line("这是一句普通的中文正文，用来解释概念。")
    assert not is_heading_line("")
    assert not is_heading_line("a" * 65)


def test_build_parent_child_chunks_preserves_sections_and_links():
    content = (
        "# 第一章 分部积分法\n"
        "分部积分公式是微积分里最常用的化简工具之一。选择 u 和 dv 遵循“反对幂三指”口诀，先选反三角函数和对数函数作为 u。\n\n"
        "【常见误区】\n"
        + "很多同学在做不定积分时把多项式放在 dv 里，导致求导后次数不降反升，结果越积越复杂。" * 8
        + "\n\n## 二、实战例题\n"
        "计算积分 x * e^x dx 时，令 u = x，dv = e^x dx，即可一步得到 (x - 1)e^x + C。"
    )
    res = build_parent_child_chunks(
        user_id=101,
        source_id="src_math_001",
        title="高数分部积分笔记",
        content=content,
        parent_size=360,
        child_size=140,
        child_overlap=30,
    )

    assert len(res.parents) >= 3
    assert len(res.children) >= len(res.parents)

    parent_ids = {p.id for p in res.parents}
    for p in res.parents:
        assert p.chunk_type == "parent"
        assert p.parent_id is None
        assert len(p.id) <= 64
        assert p.tokens

    for c in res.children:
        assert c.chunk_type == "child"
        assert c.parent_id in parent_ids
        assert len(c.id) <= 64
        assert c.tokens

    # Cross-tenant isolation: identical source_id for different users gets distinct chunk IDs
    res_other = build_parent_child_chunks(
        user_id=202,
        source_id="src_math_001",
        title="高数分部积分笔记",
        content=content,
    )
    assert res_other.parents[0].id != res.parents[0].id


def test_empty_content_falls_back_to_title():
    res = build_parent_child_chunks(
        user_id=1,
        source_id="src_empty",
        title="仅标题资料",
        content="   ",
    )
    assert len(res.parents) == 1
    assert len(res.children) == 1
    assert res.parents[0].content == "仅标题资料"


def test_tokenize_chinese_and_safe_or_tsquery():
    tokens = tokenize_chinese("Redis 分布式锁与 Lua 每日预算护栏：防止并发超扣！")
    assert "redis" in tokens
    assert "lua" in tokens
    assert "分布式" in tokens or "分布式锁" in tokens

    tsq = build_or_tsquery("如何用分部积分法计算 x*e^x + (1/2) 的不定积分？")
    assert " | " in tsq
    # Ensure no dangerous tsquery operators or punctuation remain
    for forbidden in ("(", ")", ":", "'", '"', "!", "&", "*", "+", "/"):
        assert forbidden not in tsq
