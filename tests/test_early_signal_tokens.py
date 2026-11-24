"""블로그 낱말 뽑기 시험."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from early_signal.tokens import count_posts, terms, words  # noqa: E402


def test_strips_tags_josa_stopwords_and_dates():
    w = words("<b>코디</b> 추천! 11월 겨울엔 <b>플라워</b> 레터링 맨투맨을 입었어요 3일 &amp; 20cm")
    assert "코디" not in w and "추천" not in w and "11월" not in w and "3일" not in w and "20cm" not in w
    assert "플라워" in w and "레터링" in w and "맨투맨" in w      # 맨투맨을 → 맨투맨


def test_counts_neighbor_pairs_once_per_post():
    t = terms("플라워 레터링 맨투맨 플라워 레터링")
    assert "플라워 레터링" in t and "레터링 맨투맨" in t
    c = count_posts(["플라워 레터링 플라워", "플라워 니트"])
    assert c["플라워"] == 2          # 한 글 안의 반복은 한 번
    assert c["니트"] == 1
