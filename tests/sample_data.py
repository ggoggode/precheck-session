def sample_evidences(query: str, slots: dict) -> list[dict]:
    return [
        {
            "chunk_id": "PIPA:17:1@v2024-03-15", "text": "개인정보처리자는 ... 제3자에게 제공 ...",
            "source_type": "law", "source_title": "개인정보 보호법",
            "law_area": "pipa", "article": "제17조 제1항", "article_key": "PIPA:17:1",
            "section_path": None, "effective_date": "2024-03-15", "amended_date": "2024-03-15",
            "published_date": None, "decision_date": None, "cited_articles": [],
            "status": "current", "processing_types": ["provide"],
            "obligated_parties": ["provider"], "outcome": None, "score": 0.9, "url": "",
        },
        {
            "chunk_id": "GUIDE:prov-ent", "text": "제공과 위탁의 구분은 누구의 이익을 위한 처리인지로 판단 ...",
            "source_type": "guide", "source_title": "개인정보 처리 통합 안내서",
            "law_area": "pipa", "article": None, "article_key": None,
            "section_path": "3장 > 2절", "effective_date": None, "amended_date": None,
            "published_date": "2025-07-01", "decision_date": None, "cited_articles": [],
            "status": "current", "processing_types": ["provide", "entrust"],
            "obligated_parties": ["all"], "outcome": None, "score": 0.82, "url": "",
        },
        {
            # 결정일(2017)이 조문 개정일(2024)보다 앞 → 개정 경고 떠야 함
            "chunk_id": "PREC:2016do13263", "text": "받는 쪽이 자기 이익을 위해 쓰면 제3자 제공 ...",
            "source_type": "precedent", "source_title": "대법원 2016도13263",
            "law_area": "pipa", "article": None, "article_key": None,
            "section_path": None, "effective_date": None, "amended_date": None,
            "published_date": None, "decision_date": "2017-04-07",
            "cited_articles": ["PIPA:17:1"], "status": "current",
            "processing_types": ["provide"], "obligated_parties": ["all"],
            "outcome": "violation", "score": 0.78, "url": "",
        },
    ]