# CelebrityInfo

「名人生日」iOS App 使用的名人生日資料。App 會讀取這個 repo 的 `meta.json`,發現版本較新時下載 `birthdays.json`。

## 檔案

| 檔案 | 說明 |
| --- | --- |
| `birthdays.json` | 全部名人資料(App 下載用) |
| `meta.json` | 版本號(`version`)、更新日期、人數 |
| `overrides.json` | 人工修正:移除或修改特定人物 |
| `scripts/build_data.py` | 從 Wikidata 重新產生資料 |

## 資料格式

```json
{
  "id": "Q12345",        // Wikidata QID
  "name": "周杰倫",       // 繁體中文名稱
  "en": "Jay Chou",      // 英文名稱(可省略)
  "m": 1, "d": 18,       // 生日 月/日
  "y": 1979,             // 出生年
  "dy": 2020,            // 逝世年(可省略)
  "nat": "台灣",          // 顯示用國籍
  "tags": ["TW"],        // 篩選代碼:TW / JP / KR / US(其他國家為空陣列)
  "jobs": ["歌手", "演員"],
  "rank": 85             // 知名度(維基百科語言版本數)
}
```

## 更新資料

```bash
python3 -m venv .venv
.venv/bin/pip install -r scripts/requirements.txt
.venv/bin/python scripts/build_data.py
```

GitHub Actions 每月 1 日會自動執行一次(也可在 Actions 頁面手動觸發)。

## 人工修正 / 下架

編輯 `overrides.json` 後重新執行腳本:

```json
{
  "remove": ["Q12345"],
  "edit": { "Q67890": { "name": "正確名稱", "jobs": ["歌手"] } }
}
```

## 授權

資料取自 [Wikidata](https://www.wikidata.org),以 CC0 授權釋出。
