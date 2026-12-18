from app.rag.chunker import (
    build_or_tsquery,
    build_parent_child_chunks,
    format_embedding_input,
    is_heading_line,
    split_long_prose_texttiling,
    split_sections,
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


def test_heading_hierarchy_breadcrumb_and_code_fence_protection():
    doc = (
        "# 第一章 检索系统\n"
        "介绍混合检索的总体框架。\n\n"
        "## 1.2 索引实现\n"
        "```python\n"
        "# 这是代码里的注释，不是章节标题\n"
        "def index():\n"
        "    return True\n"
        "```\n\n"
        "### 常见误区\n"
        "不要把注释当成标题。\n"
    )
    sections = split_sections(doc)
    headings = [s.heading for s in sections]
    assert "第一章 检索系统" in headings
    assert "第一章 检索系统 > 1.2 索引实现" in headings
    assert "第一章 检索系统 > 1.2 索引实现 > 常见误区" in headings
    # Code comment must NOT create a bogus heading
    assert not any("这是代码里的注释" in h for h in headings)

    emb_text = format_embedding_input("RAG 架构笔记", "第一章 检索系统 > 1.2 索引实现 > 常见误区", "该方法需要注意阈值。")
    assert "《RAG 架构笔记》" in emb_text
    assert "第一章 检索系统 > 1.2 索引实现 > 常见误区" in emb_text


def test_oversized_table_repeats_header_and_qa_pair_stays_intact():
    header = "| 模型名称 | 默认维度 | 支持自定义维度 | 备注 |\n| --- | --- | --- | --- |"
    rows = [f"| model-{i:02d} | 1024 | 支持 | 适用于中文长文档语义检索与多租户工作台场景说明第{i}条 |" for i in range(18)]
    table_doc = "## 向量模型对比\n\n" + header + "\n" + "\n".join(rows)

    res = build_parent_child_chunks(
        user_id=1,
        source_id="src_table",
        title="模型对比表",
        content=table_doc,
        parent_size=400,
        child_size=200,
        child_overlap=40,
    )
    assert len(res.parents) >= 2
    for p in res.parents:
        assert "| 模型名称 | 默认维度 | 支持自定义维度 | 备注 |" in p.content

    qa_doc = (
        "## 例题精讲\n\n"
        "例题1：计算定积分从 0 到 1 的 x*e^x dx，请写出完整步骤与最终数值。\n\n"
        "解析：令 u = x，dv = e^x dx，代入分部积分公式得 [x*e^x]_0^1 - 积分 e^x dx = e - (e - 1) = 1。"
    )
    res_qa = build_parent_child_chunks(
        user_id=1,
        source_id="src_qa",
        title="微积分例题",
        content=qa_doc,
    )
    assert len(res_qa.parents) == 1
    assert "例题1" in res_qa.parents[0].content and "解析：" in res_qa.parents[0].content


def test_long_prose_texttiling_prefers_topic_transition_over_anaphora():
    topic_a = (
        "数据库索引优化的核心在于减少磁盘随机读写并控制锁竞争。"
        "在 PostgreSQL 16 中，HNSW 向量索引通过分层导航小世界图加速高维余弦相似度检索。"
        "因此合理设置每个租户的数据隔离条件与索引维度非常关键。"
        "该方法能够在毫秒级完成数千个知识块的高精度召回，显著降低查询尾延迟。"
        "上述结构在并发写入场景下也需要配合行级锁避免覆盖冲突。"
    )
    topic_b = (
        "其次，前端交互体验决定了创作者能否顺畅完成选题到发布的完整闭环。"
        "工作台采用 Vue 3 与 Naive UI 构建液态玻璃视觉体系，并提供实时划选微调功能。"
        "用户在编辑器中选中局部段落后即可发起流式局部改写，同时保留历史版本快照。"
        "此外，系统在发布前强制执行人工门禁审核，确保每篇成稿都经过创作者本人确认。"
    )
    combined = topic_a + "\n" + topic_b
    pieces = split_long_prose_texttiling(combined, target_size=160, max_size=220, overlap_chars=45)
    assert len(pieces) >= 2
    # The transition sentence starting with "其次" should begin a new chunk rather than splitting mid-anaphora
    assert any(p.lstrip().startswith("其次") or "\n其次" in p for p in pieces[1:])


def test_long_document_uses_adaptive_elastic_window():
    long_doc = "# 深度报告\n\n" + "\n\n".join(
        f"## 第{i}节 专题分析\n" + ("这是一段用于测试长文档自适应弹性父子切片的完整论述，包含方法论、案例与数据依据。" * 24)
        for i in range(1, 5)
    )
    assert len(long_doc) > 2500
    res = build_parent_child_chunks(
        user_id=9,
        source_id="src_long_001",
        title="超长行业报告",
        content=long_doc,
    )
    assert len(res.parents) >= 4
    # Elastic long-doc parents can exceed legacy hard 620 cap while staying under max ceiling + heading overhead
    assert any(len(p.content) > 750 for p in res.parents)
    assert all(len(p.content) <= 1300 for p in res.parents)
