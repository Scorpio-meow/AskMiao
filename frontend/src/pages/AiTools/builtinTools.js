export const DEFAULT_TOOLS_METADATA = [
  {
    name: 'search_knowledge_base',
    displayName: '知識庫智慧檢索',
    category: 'knowledge',
    categoryName: '內部知識庫',
    icon: 'search',
    summary: '基於 FAISS 向量語意與 BM25 關鍵字混合檢索演算法，深入內部專業文件庫進行高精度段落比對與信賴度評分。',
    executionMode: '自主呼叫 / Function Calling',
    priority: '內部專業提問第一優先級',
    triggerTiming: '當使用者詢問公司制度、專案架構、技術文件、內部貼文細節或特定檔案內容時自動觸發。',
    examples: [
      '請查詢知識庫中關於專案架構的相關文件',
      '知識庫中有提到系統的佈署流程與注意事項嗎？',
      '查詢關於 API 規格說明的檔案內容'
    ]
  },
  {
    name: 'filter_and_count_records',
    displayName: '記錄精準統計與篩選',
    category: 'knowledge',
    categoryName: '內部知識庫',
    icon: 'analytics',
    summary: '針對知識庫中的結構化記錄、貼文與文件進行條件過濾與計數（精確 count），支援發布日期或日期區間、作者帳號與全文關鍵字篩選。',
    executionMode: '自主呼叫 / Function Calling',
    priority: '統計與清單查詢最高優先級',
    triggerTiming: '當使用者提問「總共有幾則」、「統計某年某月貼文數量」、「列出某作者的所有記錄」時強制呼叫。',
    examples: [
      '統計知識庫中 2026年8月 的全部貼文數量與內容',
      '查詢某作者的所有記錄總共有幾則？',
      '篩選包含特定關鍵字的結構化記錄清單'
    ]
  },
  {
    name: 'web_search',
    displayName: '即時聯網搜尋',
    category: 'web',
    categoryName: '聯網與外部',
    icon: 'language',
    summary: '當內部知識庫未收錄相關資料時，透過自架的 SearXNG 搜尋公開網路，並自動讀取前幾筆結果的網頁，附上與問題最相關的段落。',
    executionMode: '自主呼叫 / 自動讀取前幾筆結果',
    priority: '即時外部資訊優先',
    triggerTiming: '當詢問外部時事新聞、最新科技動態、或內部知識庫無收錄的外部公開資訊時自動呼叫。',
    examples: [
      '搜尋目前最新的 AI 技術發展動態',
      '查詢今日最新科技產業時事新聞',
      '搜尋外部開源專案的最新版本與更新紀錄'
    ]
  },
  {
    name: 'web_fetch',
    displayName: '網頁全文深入閱讀',
    category: 'web',
    categoryName: '聯網與外部',
    icon: 'description',
    summary: '讀取指定的公開網址並清理 HTML，擷取文章本文；提供想找的內容時，只回傳頁面中最相關的段落。',
    executionMode: '自主呼叫 / 內容解析',
    priority: '網址深入探討專用',
    triggerTiming: '當使用者在問題中提供特定網址連結，或搜尋結果附上的段落不足以回答時呼叫。',
    examples: [
      '請深入閱讀這個網頁並整理出重點摘要：https://example.com/article',
      '分析指定網址的技術架構與特點說明'
    ]
  }
];