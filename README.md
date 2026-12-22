# triptoWOW

WoW Forever 던전 드롭을 알려 주는 Discord 봇입니다. 게임이 처음인 사람도 버튼만 눌러 쓸 수 있습니다.

- 캐릭터를 한 번 등록하면 지금 장비와 비교해 갈 만한 던전과 바꿀 장비를 추천합니다.
- 던전, 보스, 직업별 드롭을 봅니다. 던전 34개 구역, 공격대 3개, 아이템 1,684개.
- 아이템 이름이나 종류(지팡이, 반지)로 어느 보스가 주는지 찾습니다.

## 시작하기

Python 3.11 이상이 필요합니다. [python.org](https://www.python.org/downloads/)에서 받고, Windows는 설치할 때 "Add python.exe to PATH"를 켜세요.

```
git clone https://github.com/Ziso-o/triptoWOW
cd triptoWOW
```

Windows는 `start.bat`을 더블 클릭합니다. Mac과 Linux는 `./start.sh`를 실행합니다.

처음 한 번만 세 가지 값을 물어봅니다. 맞는지 바로 확인한 뒤 `.env`에 저장합니다.

| 값 | 찾는 곳 |
|---|---|
| Discord 봇 토큰 | [Discord 개발자 포털](https://discord.com/developers/applications) > New Application > Bot > Reset Token |
| Blizzard Client ID | [Battle.net 개발자 포털](https://develop.battle.net) > API Access > Create Client |
| Blizzard Client Secret | 같은 화면 |

나머지는 자동입니다. 필요한 패키지를 설치하고, 한국어 이름을 받고, 서버 초대 주소를 보여 주고, 봇을 켭니다.

1. 화면에 나온 초대 주소를 열어 서버에 봇을 넣습니다.
2. `준비 완료`가 나오면 안내용 채널에서 `/패널설치`를 입력하고 올라온 메시지를 고정합니다.

값을 바꾸려면 `python run.py --setup`, 설정만 확인하려면 `python run.py --check`를 실행합니다. 봇은 이 창이 켜져 있는 동안 동작합니다.

### 계속 켜 두기 (Docker)

`.env.example`을 `.env`로 복사해 값을 채운 뒤 실행합니다.

```
docker compose up -d --build
```

## 명령

| 명령 | 하는 일 |
|---|---|
| `/패널설치` | 버튼 패널을 올립니다. 서버 관리 권한 필요 |
| `/캐릭터` | 내 캐릭터. 이름을 붙이면 다른 캐릭터 조회 |
| `/던전` | 던전 드롭 |
| `/아이템` | 아이템 찾기 |

## 알아둘 점

- 10레벨 이상이고 한 번 로그아웃한 캐릭터만 조회됩니다. 장비는 마지막 로그아웃 시점입니다.
- `교체 추천`은 옛 클래식 능력치와 역할별 가중치로 계산한 추정입니다. 가중치는 `advisor.py`의 `ROLES`에서 고칩니다.
- `비교해 볼 만함`은 능력치 자료가 없어 아이템 레벨만 비교한 것입니다. Forever 신규 아이템이 대부분 여기에 속합니다.
- 장신구와 발동 효과는 비교하지 않습니다.
- 저장하는 것은 Discord 사용자 ID, 캐릭터 이름, 직업, 레벨, 역할뿐이며 `var/`에만 둡니다.

## 한국어 이름

시작할 때 일주일에 한 번 자동으로 새로 받습니다. 직접 받으려면 아래를 실행합니다. `--missing`은 아직 영어인 이름을 보여 줍니다.

```
python tools/sync_korean.py --missing
```

빠진 이름은 `data/names_ko.json`에 적으면 가장 우선해서 쓰입니다.

## 시험

```
python simulator/server.py        # 토큰 없이 브라우저에서 써 보기, http://localhost:8080
python simulator/qa_cases.py      # 기능 시험 41개
python tests/expert_cases.py      # 전문가 관점 시험 19개
python tests/wire_test.py         # 가짜 Discord 서버에 실제로 접속
python tests/setup_test.py        # 설정 과정
```

시뮬레이터는 로그인이 없으니 외부에 공개하지 마세요.

## 라이선스

GPL-3.0입니다. 데이터 출처는 [THIRD_PARTY.md](THIRD_PARTY.md)에 있습니다.
