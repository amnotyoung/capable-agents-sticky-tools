# 1분 가상 데모

이 영상은 **연구 구상을 설명하는 연출된 애니메이션**입니다. LLM을 호출하지 않으며, 노드의 움직임·연결·활용 상태는 실제 실험 결과가 아닙니다.

arXiv v0.3 범위에 맞춰 무개입(N)과 행안부 프로그램 기반 개입(I)을 비교하고, 기관 내부에서 챔피언의 도움을 받은 동료가 독립적으로 활용하거나 다시 전파하는 경로를 보여줍니다. 의존·시도 중단·지원 부담도 관찰 대상으로 표시합니다. 정책 제언과 실제 설문은 이 영상에서 제외했습니다.

[완성된 1분 데모 영상 보기·다운로드](media/ai-champ-mas-concept-demo-60s.mp4)

## 재생성

Python의 Pillow·NumPy, ffmpeg·ffprobe가 필요합니다. 현재 글꼴과 내레이션은 macOS의 Apple SD Gothic Neo 및 Yuna를 사용합니다.

```sh
python3 demo/render_demo.py --preview
python3 demo/render_demo.py --voices
python3 demo/render_demo.py --render
```

- 스토리보드와 내레이션 원문: `storyboard.json`
- 출력: `artifacts/demo/ai-champ-mas-concept-demo-60s.mp4`
- 화면 점검용 이미지: `artifacts/demo/qa/contact-sheet.png`
- 렌더 명세: `artifacts/demo/render-manifest.json`

출력은 1920×1080, 30fps, 60초 H.264/AAC입니다. 한국어 음성은 합성 내레이션이며, 배경음은 코드로 만든 단순한 음향입니다. 공식 로고나 정부의 승인·보증 표현은 사용하지 않습니다.

재생성한 영상·오디오와 중간 산출물은 `.gitignore`의 `artifacts/` 규칙에 따라 Git에 포함되지 않습니다. 공유용 최종 영상은 `demo/media/`에 복사해 소스·스토리보드와 함께 추적합니다.
