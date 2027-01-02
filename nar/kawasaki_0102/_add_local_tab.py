p='index.html'
b=open(p,'rb').read().decode('utf-8')
assert b.count('\r\n')>1000
def rep(a,c):
    global b
    a=a.replace('\n','\r\n'); c=c.replace('\n','\r\n')
    assert b.count(a)==1,(a[:40],b.count(a)); b=b.replace(a,c)
rep("""        <a class="nav-link" data-tab="coursetiers" href="#" onclick="switchTab('coursetiers');return false;">コース一覧</a>
      </li>
""","""        <a class="nav-link" data-tab="coursetiers" href="#" onclick="switchTab('coursetiers');return false;">コース一覧</a>
      </li>
      <li class="nav-item">
        <!-- 2027-01-02追加: 地方競馬(南関東)の展開・MC分析ページへの入口。静的リンクのみ(データfetchなし) -->
        <a class="nav-link" data-tab="local" href="#" onclick="switchTab('local');return false;">地方</a>
      </li>
""")
rep("""<script src="https://cdn.jsdelivr.net/npm/@tabler/core@1.2.0/dist/js/tabler.min.js"></script>""","""<!-- ══ 地方タブ (2027-01-02追加、静的リンク集) ══ -->
<div id="tab-local" style="display:none">
  <div class="container-xl py-3" id="local-container" style="max-width:760px">
    <h3 class="mb-1">地方競馬</h3>
    <div class="text-secondary small mb-3">南関東（川崎）の展開・MC分析ページです。日付のページを開くと、おすすめレースと全レースの詳細が見られます。</div>
    <a class="card mb-2 text-decoration-none" href="kawasaki_0102.html">
      <div class="card-body py-3">
        <div class="d-flex justify-content-between align-items-center">
          <div><div class="fw-bold">川崎 1/2（土）</div><div class="text-secondary small">11回川崎2日目 全12レース</div></div>
          <span class="badge bg-blue-lt">最新</span>
        </div>
      </div>
    </a>
    <a class="card mb-2 text-decoration-none" href="kawasaki_0101.html">
      <div class="card-body py-3">
        <div class="fw-bold">川崎 1/1（金）</div><div class="text-secondary small">11回川崎1日目 全12レース</div>
      </div>
    </a>
    <div class="text-secondary small mt-3">どちらも参考情報です。買い目の根拠ではなく、的中の保証もありません。良・稍重／重の切り替えと、勝率・連対率・複勝率の並び替えができます。</div>
  </div>
</div>

<script src="https://cdn.jsdelivr.net/npm/@tabler/core@1.2.0/dist/js/tabler.min.js"></script>""")
rep("['logic', 'pace', 'notes', 'featured', 'win5', 'coursetiers'].forEach","['logic', 'pace', 'notes', 'featured', 'win5', 'coursetiers', 'local'].forEach")
open(p,'wb').write(b.encode('utf-8'))
print('ok', b.count('\r\n'), b.count('\n')-b.count('\r\n'))
