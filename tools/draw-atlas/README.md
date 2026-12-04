# Draw Atlas 회차 발행

매일 한국시간 14시 37분에 7개국 25개 종목의 다음 추첨을 확인한다. Draw Atlas에는 현지 마감 전인 회차의 대비 글을 발행한다. 하루 두 번 추첨하는 뉴욕 Take 5는 한국시간 오전 7시 37분에 뉴욕 저녁 회차도 확인한다. 실행 시각은 GitHub 대기열에 따라 늦어질 수 있다. Actions의 **Draw Atlas daily Blogger reports → Run workflow**에서 발행을 선택하지 않으면 공개 자료로 미리보기만 수행한다.

## 최초 연결

1. Google Cloud에서 이 블로그용 프로젝트의 **Blogger API v3**를 사용 설정하고, Google Auth Platform에서 데스크톱 앱용 OAuth 클라이언트 JSON을 내려받는다. 이 파일은 저장소 밖에 보관한다. 외부 앱의 OAuth 동의 화면이 테스트 모드이면 Blogger 갱신 토큰이 7일 후 만료될 수 있다.
2. 로컬에 Python 3와 GitHub CLI를 설치하고 `gh auth login`으로 이 저장소의 Actions 시크릿을 관리할 계정에 로그인한다.
3. 저장소 루트에서 `python tools/draw-atlas/setup_blogger.py "클라이언트 JSON의 경로"`를 실행하고 Draw Atlas를 관리하는 Google 계정으로 승인한다. 도구가 해당 블로그와 권한을 확인한 뒤 GitHub Actions 시크릿 `BLOGGER_CLIENT_ID`, `BLOGGER_CLIENT_SECRET`, `BLOGGER_REFRESH_TOKEN`을 등록한다.
4. Actions에서 첫 실제 발행을 실행한다. 실행 요약에서 `published` 및 `errors`를 보고, 로그의 공개 글 링크를 확인한다. 기존 로컬 발행 예약을 사용한다면 GitHub 발행을 확인한 뒤 로컬 예약을 일시 중지한다.

## 발행 기준

제목과 본문에는 대비할 현지 추첨 날짜를 쓰고, 운영사가 공고한 회차 번호가 있으면 함께 표시한다. 한국 로또 6/45는 공식 회차와 직전 10주 기록을 대조해 다음 회차를 정한다. 통계·당첨번호·당첨금은 확인된 지난 회차의 자료로 표시한다. 직전 결과가 아직 없거나 발행 대기 중 마감되면 예고 글을 건너뛴다. 케랄라는 운영사가 공고한 일정을 확인하고 과거 1등 티켓을 공식 PDF로 검증한다. 캐나다 글은 영어와 프랑스어로 작성한다.

이미 공개·예약·초안 상태인 같은 추첨 예고는 다시 만들지 않는다. 주간 글은 국가별 한 편으로, 게재 시점에 남아 있는 추첨을 다룬다. 과거 캐나다 결과 글을 복구할 때는 수동 실행에서 해당 글의 ID를 지정한다. 실행 요약에서 `deferred`는 일정·직전 결과 대기 또는 마감, `errors`는 수집·검증 실패를 뜻한다.
