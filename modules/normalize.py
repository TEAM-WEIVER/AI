from models.skill_graph import IT_SKILL_GRAPH

class normalize:
    @staticmethod
    def IT_skills(keywords: list[str]) -> set[str]:
        # 1. 직접 언급된 표준 태그
        canonical_tags = set()
        # 검색용 전체 태그
        searchable_index_tags = set()

        for keyword in keywords:
            # 1. 정규화 (소문자, 공백 제거)
            cleaned_keyword = keyword.lower().strip()

            # 2. 별칭 조회 (Alias Lookup) -> 표준 스킬명(canonical_name) 찾기
            canonical_name = IT_SKILL_GRAPH["aliases"].get(cleaned_keyword)

            # 3. 별칭에 없는 키워드 처리 (e.g., "리더십", "소통")
            if not canonical_name:
                # 3-1. relations에 바로 표준명이 있는지 확인 (e.g., "Java"가 바로 입력된 경우)
                if cleaned_keyword.title() in IT_SKILL_GRAPH["relations"]:
                    canonical_name = cleaned_keyword.title()
                # 3-2. 그래프에 아예 없는 단어면, 원본 키워드를 그대로 태그로 사용
                else:
                    # 첫 글자를 대문자로 변환하여 태그로 추가 (일관성)
                    canonical_tags.add(keyword.title())
                    searchable_index_tags.add(keyword.title())
                    continue # 다음 키워드로 넘어감

            # 4. 관계 조회 (Relation Lookup) -> 확장 태그 가져오기
            
            # 4-1. 표준 스킬명 자체를 태그에 추가
            canonical_tags.add(canonical_name)
            searchable_index_tags.add(canonical_name)
            
            # 4-2. 표준 스킬명에 연결된 관련 태그들 추가
            skill_info = IT_SKILL_GRAPH["relations"].get(canonical_name)
            
            if skill_info and "tags" in skill_info:
                # list를 set에 한꺼번에 추가 (union)
                searchable_index_tags.update(skill_info["tags"])

        return canonical_tags, searchable_index_tags
