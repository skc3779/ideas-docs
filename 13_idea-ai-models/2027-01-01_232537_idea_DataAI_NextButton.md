실행시간 : 2027-01-01_232537

# NextButton: 낯선 가전을 카메라로 비추면 지금 눌러야 할 단추 하나만 짚어 주는 AI

> 짧은 문서: 판정과 근거만 담았다. 핵심 기능, 실행 계획, 첫 고객 확보, 일정, 위험은 정하지 않았다.

- **영역**: 데이터 및 인공지능 (Data & AI) / 생활 LLM App(RAG/에이전트)
- **직전 실행과의 관계**: 신규
- **문제**: OpenAI는 실시간 영상이 단계별 안내에 특히 쓸모 있다고 소개했다. 처음 쓰는 보일러나 세탁기 앞에서는 설명서의 단추와 눈앞의 단추를 맞춰 보기 어렵다(추정).
- **겪는 사람**: 이사한 사람, 숙소에 묵는 사람, 새 가전을 들인 어르신이 처음 쓸 때 겪는다(추정).
- **지금 해결법**: 설명서를 찾거나 영상으로 검색하고 가족에게 전화한다(추정). 모델이 조금만 달라도 단추 위치가 맞지 않는다.
- **해결 방안**: 제품 이름표를 먼저 비춰 맞는 설명서를 찾는다. 이어서 화면 위에 다음에 누를 단추를 표시하고, 눌린 것을 확인한 뒤 다음으로 넘어간다.
- **돈을 낼 사람**: 부모님 댁 가전을 대신 등록해 두려는 자녀가 연 19,000원을 낸다(가설).

## 실현 가능성 점수: **2 / 5**
- **점수를 정한 이유**: 가전 설명서를 넓게 확보해야 하고, 가스나 전기 제품을 잘못 안내하면 위험하다.

### 생활 유익성
- **1. 실제 불편**: `부분` — 쓸모 소개만 있고 겪은 사람이 없다
- **2. 크기**: `부분` — 처음 쓸 때만 잠깐 겪는다
- **3. 수익**: `부분` — 자녀가 낼 수 있으나 근거가 없다
- **4. 끌림**: `충족` — 비추면 누를 곳이 보인다
- **5. 실현성**: `부분` — 단추를 잘못 짚으면 위험할 수 있다

## 참고 RSS FEED
### Introducing GPT-Live-1.2 with full-duplex video
- **소스**: OpenAI Blog
- **링크**: https://openai.com/index/introducing-gpt-live-1-2
- **요약정보**: A new voice model that can listen, speak, and see—all at the same time We’re introducing GPT‑Live‑1.2, our smartest and most natural-sounding voice model yet, with native support for full-duplex video. With GPT‑Live‑1.2, ChatGPT can listen, speak, and see all at once with the same natural back-and-forth you’re used to with earlier GPT‑Live models. Live video is particularly useful for things like step-by-step guidance, proactive feedback, and translating written text. For example, you can point ...
- **이 아이디어와의 연결**: 실시간 영상이 단계별 안내에 쓸모 있다는 회사 발표
