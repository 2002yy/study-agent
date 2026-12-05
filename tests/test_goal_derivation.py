"""Question-derived goals and token boundaries."""
from __future__ import annotations

from src.web.link_discovery import derive_sub_goals, question_terms


def test_two_clause_question_splits_into_two_goals():
    question = "PostgreSQL 的 MVCC 如何避免读写互相阻塞？它带来的主要代价是什么？"
    goals = derive_sub_goals(question)
    assert len(goals) == 2
    labels = [label for label, _terms in goals]
    assert all(label in question for label in labels)      # labels come from the question
    joined = " ".join(" ".join(terms) for _label, terms in goals)
    assert "阻塞" in joined and "代价" in joined


def test_terms_are_a_subset_of_the_question_tokens():
    """Derivation may not smuggle in knowledge the question does not carry."""
    question = "Minecraft 中漏斗与投掷器在物品传输上的区别是什么？如何用于自动化排序？"
    allowed = question_terms(question)
    goals = derive_sub_goals(question)
    assert goals
    for _label, terms in goals:
        assert set(terms) <= allowed, set(terms) - allowed


def test_single_goal_question_is_not_split():
    assert derive_sub_goals("Python 3.13 是什么时候发布的？") == ()
    assert derive_sub_goals("") == ()


def test_english_words_containing_and_or_are_not_split():
    goals = derive_sub_goals("Compare standard methods and sorting options?")
    labels = [label for label, _terms in goals]
    assert len(labels) == 2, labels
    assert all(len(label.strip()) >= 4 for label in labels), labels
    assert "standard" in labels[0], labels


def test_english_multi_question_splits():
    goals = derive_sub_goals(
        "How does PostgreSQL MVCC reduce blocking? What maintenance cost does it add?")
    assert len(goals) == 2, goals
