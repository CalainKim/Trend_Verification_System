"""Read-only workspace status for the v9 navigation. No browser credentials."""
from monitor_analysis import configuration


def settings():
    return dict(analysis=configuration(), rules=[
        dict(label='관심량', value='대상이 등장한 고유 문서 수. 긍정, 부정과 단순 언급 포함'),
        dict(label='상승 후보', value='같은 수집 구간의 이전 두 기간보다 관심 문서 수와 비중이 모두 증가'),
        dict(label='반복 확인', value='비교 구간 문서 3건 이상, 작성자 2명 이상, 원글 2개 이상'),
        dict(label='연결', value='저장 문장으로 확인한 직접 관계와 같은 옷을 통한 관계'),
        dict(label='심층분석 대상', value='사전에 정리된 브랜드 또는 구체 속성 이슈 하나'),
        dict(label='내부 상품', value='확정 또는 보류 분석에서 최대 5개. 보류는 참고 상품으로 표시'),
        dict(label='상품 순서', value='필수 조건을 충족한 유사도 1위와 보조 특징이 다양한 최대 4개'),
    ])
