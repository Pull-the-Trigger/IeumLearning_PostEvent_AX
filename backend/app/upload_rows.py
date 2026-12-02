"""업로드 미리보기의 '행 단위' 안내 (참가자 명단·후속 연락 기록·발행 글 공통, rowsPreview).

미리보기와 저장은 같은 분석 함수를 쓰므로 저장 결과에 들어 있는 rowsPreview 도 미리보기와 같은 값입니다.
  fileRows 파일 행 / newRows 새로 들어옴 / changedRows 바뀜 / sameRows 그대로 / skippedRows 넣지 않음 /
  saveRows 저장할 행 (새 + 바뀜 + 그대로. 오류가 있어 저장할 수 없으면 0)
  newSamples·changedSamples 는 앞의 몇 줄, skipped 는 넣지 않는 행 전부(최대 SKIP_LIMIT)와 이유.
"""
SAMPLE_LIMIT = 5
SKIP_LIMIT = 50


def norm(value):
    return "" if value is None else str(value).strip()


def changes(old, new, labels):
    """바뀐 칸 [{field, before, after}] (labels: {칸 이름: 화면 이름})."""
    return [{"field": label, "before": norm(old.get(key)), "after": norm(new.get(key))}
            for key, label in labels.items() if norm(old.get(key)) != norm(new.get(key))]


def build(file_rows, new_items, changed_items, same, skipped, savable=True):
    """new_items [{line, label}], changed_items [{line, label, changes}], skipped [{line, label, reason}]."""
    skipped = sorted(skipped, key=lambda item: item["line"])
    return {"fileRows": file_rows, "newRows": len(new_items), "changedRows": len(changed_items), "sameRows": same,
            "skippedRows": len(skipped), "saveRows": len(new_items) + len(changed_items) + same if savable else 0,
            "newSamples": new_items[:SAMPLE_LIMIT], "changedSamples": changed_items[:SAMPLE_LIMIT],
            "skipped": skipped[:SKIP_LIMIT]}
