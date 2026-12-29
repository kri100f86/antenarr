"""The panel's look: styles, icons and its only script. No external resources."""

CSS = """
:root{color-scheme:dark;--bg:#06090b;--side:#0a0f11;--card:#0d1417;--card2:#111a1d;--line:#1d292d;--ink:#eef5f6;--muted:#8fa1a6;--a:#ff3e00;--a-rgb:255,62,0;--a-soft:rgba(var(--a-rgb),.13);--on-a:#1a0600;--plex:#e5a00d;--jf:#a86be0;--rad:#ffc230;--ok:#35c27a;--bad:#f0655a;--r:12px}
/* the earlier look, chosen in Settings */
:root[data-theme=turquoise]{--a:#19c3d6;--a-rgb:25,195,214;--on-a:#04181b}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--a);text-decoration:none}
h1,h2,h3,p{margin:0}
svg.i{width:18px;height:18px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
:focus-visible{outline:2px solid var(--a);outline-offset:2px}
.sprite{position:absolute;width:0;height:0;overflow:hidden}

/* Layout: left bar */
.side{position:fixed;inset:0 auto 0 0;width:232px;background:var(--side);border-right:1px solid var(--line);display:flex;flex-direction:column;padding:16px 10px 14px;gap:4px;z-index:5}
.brand{display:flex;align-items:center;gap:11px;font-weight:700;font-size:18px;letter-spacing:-.01em;padding:0 6px 16px;color:var(--ink);white-space:nowrap}
.brand img{width:34px;height:34px;flex:none;border-radius:8px}
.side nav{display:flex;flex-direction:column;gap:3px;border-top:1px solid var(--line);padding-top:12px}
.nav{position:relative;display:flex;align-items:center;gap:12px;padding:10px 12px;border-radius:9px;color:var(--ink);font-weight:500}
.nav:hover{background:var(--card)}
.nav.on{background:var(--card2)}
.nav.on::before{content:"";position:absolute;left:0;top:8px;bottom:8px;width:3px;border-radius:3px;background:var(--a)}
.nav.on svg{color:var(--a)}
.nav .count{margin-left:auto;font-size:12px;font-weight:700;background:var(--a-soft);color:var(--a);border-radius:6px;padding:1px 7px}
.side .foot{margin-top:auto;display:flex;flex-direction:column;gap:8px}
.side .head{display:flex;align-items:center;gap:8px;padding-bottom:16px}.side .head .brand{padding-bottom:0}.side .head .gear{margin-left:auto}
.gear{display:inline-flex;align-items:center;justify-content:center;width:38px;height:38px;border-radius:9px;border:1px solid var(--line);color:var(--ink);flex:none}
.gear:hover,.gear.on{color:var(--a);background:var(--a-soft)}.gear svg{width:20px;height:20px}
.srv{display:flex;align-items:center;gap:9px;background:var(--card);border:1px solid var(--line);border-left:3px solid var(--c);border-radius:9px;padding:8px 11px;font-size:13px}
.srv span:last-child{color:var(--muted);margin-left:auto;font-size:12px}
.plex{--c:var(--plex)}.jf{--c:var(--jf)}.rad{--c:var(--rad)}.srv.off{--c:#4a5d62}.srv.bad .dot{background:var(--bad)}.srv.bad span:last-child{color:var(--bad)}
.dot{width:8px;height:8px;border-radius:50%;background:var(--c,var(--ok));display:inline-block;flex:none}
.logout{width:100%;justify-content:flex-start!important;background:none!important;border-color:transparent!important}
.tabs{display:none}
.main{margin-left:232px;padding:22px 28px 48px;max-width:1532px}

/* Headings */
.top{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-bottom:18px}
.top h1,.sec h2{display:flex;align-items:center;gap:10px;font-size:19px;font-weight:700;letter-spacing:-.01em}
.top h1 svg,.sec h2 svg{color:var(--a);width:22px;height:22px}
.top .grow{flex:1}
.upd{color:var(--muted);font-size:13px}
.sec{margin-top:28px;scroll-margin-top:16px}
.sec>header{display:flex;align-items:center;gap:10px;margin-bottom:12px}
.pill{font-size:12px;font-weight:600;background:var(--card2);border:1px solid var(--line);border-radius:20px;padding:2px 10px;color:var(--ink);white-space:nowrap}

/* Buttons and fields */
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:38px;padding:7px 15px;border-radius:9px;border:1px solid var(--line);background:var(--card2);color:var(--ink);font-family:inherit;font-size:14px;font-weight:600;line-height:1;cursor:pointer;white-space:nowrap}
.btn:hover{border-color:#2f4348}
.btn.primary{background:var(--a);border-color:var(--a);color:var(--on-a)}
.btn.sm{min-height:32px;padding:4px 11px;font-size:13px;border-radius:7px}
.btn.srvb,.btn.rad{border-color:color-mix(in srgb,var(--c) 45%,transparent);background:color-mix(in srgb,var(--c) 14%,transparent)}
.btn.srvb::before{content:"";width:0;height:0;border-left:7px solid var(--c);border-top:4.5px solid transparent;border-bottom:4.5px solid transparent}
input[type=text],input[type=url],input[type=password],input[type=number],input[type=search],select{font:inherit;color:var(--ink);background:var(--bg);border:1px solid #27373c;border-radius:9px;padding:9px 12px;width:100%;min-height:40px}
input:focus,select:focus{border-color:var(--a);outline:2px solid var(--a-soft);outline-offset:0}
::placeholder{color:#66787d}

/* Counters */
.tiles{display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));gap:14px}
.hint+.tiles{margin-top:16px}
.tile{display:flex;align-items:center;gap:14px;background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:15px 16px;color:var(--ink)}
.tiles.n6 .tile{padding:15px 12px;gap:10px}
.tile:hover{border-color:#2f4348}
.tile i{width:40px;height:40px;border-radius:9px;background:var(--a-soft);color:var(--a);display:grid;place-items:center;flex:none}
.tile b{display:block;font-size:24px;line-height:1.15;font-variant-numeric:tabular-nums}
.tile span{color:var(--muted);font-size:13px}

/* Now on TV */
.nowgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:16px}
.now{position:relative;display:flex;flex-direction:column;background:linear-gradient(115deg,color-mix(in srgb,var(--tint) 24%,var(--card)),var(--card) 62%);border:1px solid var(--line);border-radius:14px;overflow:hidden}
.now::before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--edge)}
.now .body{display:flex;gap:16px;padding:16px 16px 14px 20px}
.now .body>.poster{width:96px;flex:none;align-self:flex-start}
.now .info{flex:1;min-width:0;display:flex;flex-direction:column}
.chan{min-height:34px;display:flex;align-items:center;gap:9px;font-weight:600;font-size:14px}
.chanmark{width:30px;height:30px;border-radius:50%;background:var(--card2);border:1px solid var(--line);display:grid;place-items:center;font:700 10px/1 system-ui,sans-serif;flex:none}
/* station logos: nearly all are light or colourful, so no backing; a glow saves the dark ones */
.logo{height:34px;width:auto;max-width:66px;object-fit:contain;flex:none;filter:drop-shadow(0 0 1px rgba(255,255,255,.5))}
.film p .logo{height:20px;max-width:36px;vertical-align:top;margin-right:7px}
.film p{line-height:20px}
.ph .logo{height:auto;max-height:44px;max-width:44px}
.now h3{font-size:17px;margin-top:9px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.year{color:var(--muted);font-size:13px}
.bar{height:6px;border-radius:6px;background:rgba(var(--a-rgb),.2);overflow:hidden;margin-top:auto}
.bar span{display:block;height:100%;width:var(--p);background:var(--a);border-radius:6px}
.times{display:flex;justify-content:space-between;gap:8px;font-size:13px;color:var(--muted);margin-top:7px;font-variant-numeric:tabular-nums;white-space:nowrap}
.times em{font-style:normal;color:var(--a);overflow:hidden;text-overflow:ellipsis}
.now footer{display:flex;align-items:center;gap:8px;padding:9px 12px 9px 20px;background:rgba(255,255,255,.028);border-top:1px solid var(--line);font-size:13px;color:var(--muted)}
.now footer .grow{flex:1}


/* Posters: under the image there is always a backing with the title, seen when there is no poster */
.poster{position:relative;aspect-ratio:2/3;border-radius:9px;overflow:hidden;background:linear-gradient(165deg,var(--p1),var(--p2));border:1px solid rgba(255,255,255,.09);container-type:inline-size}
.poster img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.poster strong{position:absolute;left:9cqw;right:9cqw;bottom:13cqw;font-size:11.5cqw;line-height:1.2;padding-top:.15em;hyphens:auto;text-transform:uppercase;letter-spacing:.02em;text-shadow:0 1px 6px rgba(0,0,0,.6);display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:6;overflow:hidden;overflow-wrap:break-word}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(148px,1fr));gap:18px 16px}
.film{min-width:0}
.film .poster{margin-bottom:9px}
.badge{position:absolute;left:7px;top:7px;z-index:1;background:rgba(3,8,10,.8);border-radius:6px;padding:2px 8px;font-size:12px;font-weight:700;font-variant-numeric:tabular-nums}
.dots{position:absolute;right:7px;top:7px;z-index:1;display:flex;gap:4px;background:rgba(3,8,10,.8);border-radius:20px;padding:6px 7px}
.film h3{font-size:14px;line-height:1.3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.film p{font-size:12.5px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.film .links{display:flex;gap:6px;margin-top:8px}
/* one button that opens the film, the other server folded */
.opener{display:flex;flex-wrap:wrap;align-items:flex-start;gap:6px}
.now footer{align-items:flex-start}.now footer .quiet{white-space:nowrap;min-height:42px}
.btn.open{min-height:42px;padding:6px 16px;gap:7px;font-size:14.5px}
.btn.open small{font-size:11.5px;font-weight:600;opacity:.7}
.opener>.open{background:var(--a);border-color:var(--a);color:var(--on-a)}
.more summary,.rep summary{list-style:none;cursor:pointer;color:var(--muted)}
.more summary::-webkit-details-marker,.rep summary::-webkit-details-marker{display:none}
.more summary{display:flex;align-items:center;min-height:42px;padding:0 8px;font-size:13px;font-weight:600}
.more summary::after,.rep summary::after{content:"▾";margin-left:4px}
.more[open] summary::after,.rep details[open] summary::after{content:"▴"}
.film .opener{flex-direction:column;align-items:stretch;gap:0;margin-top:8px}
.film .more summary{justify-content:center;min-height:30px;font-size:12px}
.film .btn.open{padding:6px 4px;font-size:13px;gap:5px}
.rep{font-size:12px;line-height:1.45;color:var(--muted);overflow-wrap:anywhere}
.rep b{color:var(--ink);font-weight:600}
.rep summary{display:inline-block;padding:3px 0}
.film .rep{margin-top:7px;white-space:normal}
.film .rep>b,.film .rep>span{display:block}
.film .rep p{font-size:12px;white-space:normal;line-height:1.45;margin-top:3px}
.now>.rep{padding:0 16px 10px 20px}
.quiet{display:inline-flex;align-items:center;gap:6px;background:none;border:0;padding:6px 0;color:var(--muted);font:inherit;font-size:12px;text-align:left;cursor:pointer}
.quiet:hover{color:var(--ink)}
.quiet svg{width:14px;height:14px;color:inherit}
.act .quiet svg{color:inherit}
.act .grow{flex:1}
.then{margin-bottom:14px}
h2.then{font-size:17px;margin:20px 0 12px}
.find{display:flex;gap:8px;max-width:560px;margin-bottom:10px}
.find input{flex:1;min-width:0}
.find .btn{flex:none}
form.then{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));align-items:end;gap:12px;max-width:760px;margin-top:12px}
.toast{position:fixed;left:50%;transform:translateX(-50%);bottom:18px;z-index:20;display:flex;align-items:center;gap:12px;width:max-content;max-width:calc(100% - 24px);background:var(--card2);border:1px solid var(--a);border-radius:12px;padding:9px 10px 9px 16px;box-shadow:0 10px 30px rgba(0,0,0,.55);font-size:14px}
.toast span{min-width:0;overflow-wrap:anywhere}
.toast .x{color:var(--muted);font-size:22px;line-height:1;padding:4px 6px}
.kept{list-style:none;margin:0;padding:0}
.kept li{display:flex;align-items:center;gap:12px;padding:8px 0;border-top:1px solid var(--line)}
.kept li span{flex:1;min-width:0;overflow-wrap:anywhere}
.set>.wide{grid-column:1/-1}
#unwanted,#account{margin-top:16px}
.film .links .btn{flex:1;min-width:0;padding:4px;gap:5px;font-size:12px}

/* Missing */
.hint{color:var(--muted);font-size:14px;max-width:70ch}
.missgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(400px,1fr));gap:14px}
.miss{display:flex;gap:16px;align-items:flex-start;background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:14px}
.miss>.poster,.miss>.ph,.head>.poster{width:104px;flex:none}
.poster.unsure img{filter:brightness(.62) saturate(.7)}
.poster.unsure::after{content:"?";position:absolute;right:6px;top:6px;width:24px;height:24px;border-radius:50%;background:rgba(3,8,10,.85);color:var(--rad);display:grid;place-items:center;font-weight:700;font-size:14px}
.ph{aspect-ratio:2/3;flex:none;border-radius:7px;border:1px dashed #2c3e43;background:repeating-linear-gradient(135deg,transparent 0 7px,rgba(255,255,255,.03) 7px 14px);display:grid;place-items:center;color:#547077}
.miss .what{flex:1;min-width:0;display:flex;flex-direction:column;gap:5px;align-self:stretch}
.miss h3{font-size:16px;line-height:1.3;overflow-wrap:anywhere}
.miss p{font-size:13px;color:var(--muted);overflow-wrap:anywhere}
.miss .when,.when span{display:flex;align-items:center;gap:4px 8px}.miss .when{flex-wrap:wrap}
.miss .when .logo{height:22px;max-width:44px}
.miss .maybe{display:flex;gap:8px;color:var(--ink);background:rgba(255,194,48,.1);border:1px solid rgba(255,194,48,.35);border-radius:8px;padding:6px 9px;margin-top:3px}
.maybe svg{color:var(--rad);width:16px;height:16px;margin-top:1px}.maybe span{min-width:0}
.scores{display:flex;flex-wrap:wrap;gap:6px;list-style:none;margin:3px 0 0;padding:0}
.scores li{font-size:12.5px;color:var(--muted);background:var(--card2);border:1px solid var(--line);border-radius:6px;padding:2px 8px;white-space:nowrap}
.scores b{color:var(--ink);font-variant-numeric:tabular-nums}
.miss summary{font-size:13px;line-height:1.45;cursor:pointer;list-style:none;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;overflow:hidden;overflow-wrap:anywhere}
.miss summary::-webkit-details-marker{display:none}
.miss details[open] summary{display:block}
.miss .out{display:flex;flex-wrap:wrap;gap:0 14px}
.out a{font-weight:600;padding:4px 0}.out span{padding:4px 0}
.out a:hover{text-decoration:underline}
.order{margin:14px 0 0}
.order+.hint{margin-top:10px}
.chips a[aria-current]{background:var(--a-soft);color:var(--a)}
.head{display:flex;gap:14px}.head>div:last-child{min-width:0}
.head .scores{margin-top:10px}
.miss time{display:inline-block;font-size:12.5px;font-weight:600;color:var(--a);background:var(--a-soft);border-radius:6px;padding:1px 8px;font-variant-numeric:tabular-nums;white-space:nowrap}

.miss{scroll-margin-top:16px}
.miss:target{border-color:var(--a)}
.act{display:flex;flex-wrap:wrap;align-items:center;gap:8px 10px;font-size:13px}
.act svg{width:15px;height:15px;color:var(--c)}
.miss .act{margin-top:auto;padding-top:4px}.miss .act:empty{display:none}
.as{color:var(--muted);overflow-wrap:anywhere}
.state{--c:var(--rad);display:inline-flex;align-items:center;gap:7px;font-weight:600}
.act form{display:contents}
.state.have{--c:var(--ok)}.state.gone{--c:var(--muted)}
.state::before{content:"";width:8px;height:8px;border-radius:50%;background:var(--c)}
.picks{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px;margin-top:18px}
.picks .card p:not(.note){font-size:14px}
.picks .act{margin-top:auto}

/* Settings */
.chips{display:flex;gap:2px;flex-wrap:wrap;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:3px;width:fit-content;max-width:100%;margin-bottom:18px}
.chips a{padding:6px 14px;border-radius:7px;color:var(--ink);font-weight:600;font-size:14px}
.chips a:hover{background:var(--a-soft);color:var(--a)}
.set{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;max-width:1080px;scroll-margin-top:16px}
.card>.btn{align-self:flex-start}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;display:flex;flex-direction:column;gap:14px;scroll-margin-top:16px;min-width:0;margin:0}
.wide{grid-column:1/-1}
.card.server{border-left:4px solid var(--c)}
.card h2{font-size:17px;display:flex;align-items:center;gap:10px}
.card h2 svg{color:var(--a)}
.card h2 .switch,.card h2 .pill{margin-left:auto}
.field{display:flex;flex-direction:column;gap:6px;font-size:13px;font-weight:600;color:var(--muted)}
.field input,.field select{font-weight:400;font-size:15px}
.note{font-size:13px;color:var(--muted)}
.status .dot{background:var(--ok)}
.status{display:flex;align-items:center;gap:9px;font-size:13.5px;border-radius:9px;padding:9px 12px;background:rgba(53,194,122,.11);border:1px solid rgba(53,194,122,.35)}
.switch{display:inline-flex;align-items:center;gap:9px;font-size:13.5px;font-weight:500;cursor:pointer;line-height:1.35}
.switch input{appearance:none;-webkit-appearance:none;width:38px;height:22px;border-radius:22px;background:#26353a;position:relative;margin:0;flex:none;cursor:pointer;transition:background .15s}
.switch input::after{content:"";position:absolute;width:16px;height:16px;border-radius:50%;background:#fff;left:3px;top:3px;transition:left .15s}
.switch input:checked{background:var(--a)}
.switch input:checked::after{left:19px}
.checks{display:flex;flex-wrap:wrap;gap:8px}
.check{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--line);border-radius:9px;padding:7px 12px;cursor:pointer;font-size:14px;font-weight:500;color:var(--ink);min-width:0}
.check:has(:checked){border-color:rgba(var(--a-rgb),.6);background:var(--a-soft)}
.check span{overflow:hidden;text-overflow:ellipsis}
.check input{accent-color:var(--a);margin:0;width:16px;height:16px;flex:none}
.row{display:flex;flex-direction:column;gap:9px;padding-bottom:14px;border-bottom:1px solid var(--line)}
.row .check{padding:5px 10px;font-size:13px}
.rowline{display:flex;align-items:center;gap:12px}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;align-items:end}
.search{position:relative}
.search svg{position:absolute;left:12px;top:11px;color:var(--muted)}
.search input[type=search]{padding-left:38px}
.guides{display:flex;flex-direction:column;gap:6px}
.guides[hidden],.err[hidden],#box[hidden],#link[hidden],#switched .btn[hidden],.channels[hidden],#gone[hidden],#gone [hidden],#lacking[hidden]{display:none}
#switched{flex-wrap:wrap;scroll-margin-bottom:140px}#switched>span{flex:1;min-width:220px;overflow-wrap:anywhere}
#gone,#gone p{flex-basis:100%;margin:0}#gone p.bad{color:var(--bad);font-weight:600}
#lacking{display:flex;flex-direction:column;align-items:flex-start;gap:8px;scroll-margin-top:16px}#lacking p{margin:0}
.btn:disabled{opacity:.5;cursor:wait}
#switched.fine{background:rgba(53,194,122,.11);border-color:rgba(53,194,122,.35)}#switched.fine svg{color:var(--ok)}
#box{display:flex;flex-direction:column;gap:12px}
.guides h3{font-size:14px;margin:6px 0 0}
.check.guide{display:flex;align-items:flex-start;padding:9px 12px}
.guide input{margin-top:3px}
.guide span{display:flex;flex-direction:column}
.guide small{font-size:13px;font-weight:400;color:var(--muted)}
.channels{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:6px;grid-auto-rows:38px;max-height:260px;overflow:auto;padding-right:4px}
.channels .check{overflow:hidden;white-space:nowrap}
.channels [hidden]{display:none}
/* Setup wizard */
.wizard{max-width:680px;margin:0 auto;padding:18px 16px 40px;display:flex;flex-direction:column;gap:16px}
.wiztop{display:flex;align-items:center;justify-content:space-between;gap:12px}
.wiztop .brand{padding:0}
.wizard h1{font-size:22px;letter-spacing:-.01em}
.steps{display:grid;grid-template-columns:repeat(var(--n),1fr);gap:6px;margin-top:-8px}
.steps span{height:5px;border-radius:5px;background:var(--line)}
.steps span.on{background:var(--a)}
.wizard form{display:flex;flex-direction:column;gap:14px}
.wizard .chips{margin:0}
.wizard .channels{max-height:48vh}
.wizard .grid{grid-template-columns:repeat(auto-fill,minmax(130px,1fr))}
.wiznav{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
.wiznav .grow{flex:1}
.empty .wiznav{justify-content:center}
ul.found{list-style:none;gap:10px}
.found li{display:flex;gap:10px;align-items:center}.found li svg{color:var(--a)}
.wizlink{display:flex;flex-wrap:wrap;align-items:center;gap:6px 12px;margin-bottom:16px}
.savebar{grid-column:1/-1;position:sticky;bottom:0;display:flex;justify-content:flex-end;gap:14px;align-items:center;padding:14px 0;background:linear-gradient(rgba(6,9,11,0),var(--bg) 35%);z-index:3}

/* Settings: a short list of topics, then one screen each */
.topics{display:flex;flex-direction:column;gap:8px;max-width:720px}
.tlink{display:flex;align-items:center;gap:14px;min-height:64px;background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:11px 16px;color:var(--ink)}
.tlink:hover{border-color:#2f4348}
.tlink>svg{color:var(--a);width:22px;height:22px}
.tlink>span:not(.go){flex:1;min-width:0;display:flex;flex-direction:column}
.tlink small{font-size:13px;color:var(--muted);overflow-wrap:anywhere}
.tlink small.bad{color:var(--bad);font-weight:600}
.tlink .go{color:var(--muted);font-size:22px;line-height:1}
.topics+.wizlink{margin:20px 0 0}
.set.topic{grid-template-columns:minmax(0,1fr);max-width:720px}
.back{margin:-10px 0 6px}.back a{display:inline-flex;align-items:center;gap:6px;min-height:40px;font-weight:600;font-size:14px}
.set.topic+.set.topic{margin-top:16px}
.how{margin-top:-12px}
.how summary,.adv>summary,.rowmore summary{cursor:pointer;color:var(--muted);font-weight:600;font-size:13.5px;padding:8px 0}
.how p{margin:2px 0 8px}
.adv>.card{margin-top:4px}
.warn{display:flex;gap:10px;align-items:flex-start;background:rgba(255,194,48,.1);border:1px solid rgba(255,194,48,.35);border-radius:10px;padding:10px 13px;font-size:13.5px}
.warn svg{color:var(--rad);margin-top:1px}
.row .switch{font-size:15px}
.rowmore summary{padding:4px 0}
.rowmore input[type=text]{margin:4px 0 8px}
.hides>span{display:flex;flex-direction:column}
.hides small{display:none;font-size:12px;font-weight:400;color:var(--muted)}
.hides:has(input:not(:checked)) small{display:block}
/* the channels: on their own screen with a script, in the card without one */
.picker{display:flex;flex-direction:column;gap:10px}
.only,.pickfoot{display:none}
.js .picker{display:none}
.js .picker.open{display:flex;position:fixed;inset:0;z-index:30;background:var(--bg);padding:14px max(14px,calc((100% - 900px)/2)) calc(10px + env(safe-area-inset-bottom))}
.picker.open h2{font-size:19px}
.picker.open .channels{flex:1;min-height:0;max-height:none;align-content:start}
.js .only{display:inline-flex;align-self:flex-start}
.js .pickfoot{display:flex;align-items:center;justify-content:space-between;gap:12px}
.pickfoot .btn{min-width:150px;min-height:46px}
body.locked{overflow:hidden}
dialog{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:14px;padding:20px;width:min(340px,calc(100% - 32px))}
dialog::backdrop{background:rgba(0,0,0,.65)}
dialog p{font-size:17px;font-weight:700;margin-bottom:14px}
dialog .act{flex-direction:column;align-items:stretch}
dialog .btn{min-height:44px}

/* Messages and states */
.banner,.err{display:flex;align-items:center;gap:11px;border-radius:10px;padding:11px 14px;margin-bottom:14px;font-size:14px;flex-wrap:wrap}
.banner{background:var(--a-soft);border:1px solid rgba(var(--a-rgb),.4)}
.err{background:rgba(240,101,90,.12);border:1px solid rgba(240,101,90,.45);flex-wrap:nowrap}
.err svg{color:var(--bad)}
.spin{width:16px;height:16px;border-radius:50%;border:2px solid rgba(var(--a-rgb),.3);border-top-color:var(--a);animation:spin .8s linear infinite;flex:none}
@keyframes spin{to{transform:rotate(1turn)}}
.empty{display:flex;flex-direction:column;align-items:center;text-align:center;gap:8px;padding:30px 20px;border:1px dashed #27383d;border-radius:14px;color:var(--muted)}
.empty svg{width:30px;height:30px;color:var(--a)}
.empty b{color:var(--ink);font-size:16px}
.empty .btn{margin-top:6px}

/* Sign in */
.gate{display:flex;flex-direction:column;min-height:100vh;align-items:center;justify-content:center;gap:16px;padding:24px;background:radial-gradient(700px 420px at 50% 22%,rgba(var(--a-rgb),.11),transparent 70%)}
.gate .box{width:100%;max-width:370px;display:flex;flex-direction:column;gap:14px;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:28px}
.gate .brand{flex-direction:column;padding:0;font-size:22px;gap:12px}
.gate .brand img{width:52px;height:52px;border-radius:12px}
.gate p{color:var(--muted);text-align:center;font-size:14px}
.gate .err{margin:0}
.gate .btn{min-height:44px}
.about{margin-top:32px;padding-top:14px;border-top:1px solid var(--line);font-size:12.5px;color:var(--muted);text-align:center}
.about a{display:inline-block;padding:6px 0;text-decoration:underline}
.gate .about{margin:0;padding:0;border:0}

@media (min-width:1101px){.channels{max-height:800px}}
@media (max-width:1380px){.tiles.n6{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (max-width:1100px){.tiles{grid-template-columns:repeat(3,minmax(0,1fr))}.set{grid-template-columns:minmax(0,1fr)}}
@media (max-width:760px){
  .side{position:static;width:auto;flex-direction:row;align-items:center;border-right:0;border-bottom:1px solid var(--line);padding:11px 14px}
  .side .brand{padding:0;font-size:17px}.side .brand img{width:30px;height:30px}
  .side .head{flex:1;padding:0}
  .side nav,.side .foot{display:none}
  .tabs{display:grid;grid-template-columns:repeat(4,1fr);position:fixed;left:0;right:0;bottom:0;background:var(--side);border-top:1px solid var(--line);z-index:10;padding:4px 6px calc(4px + env(safe-area-inset-bottom))}
  .tabs a{display:flex;flex-direction:column;align-items:center;gap:3px;padding:7px 2px;border-radius:9px;font-size:11.5px;font-weight:600;color:var(--muted)}
  .tabs a svg{width:21px;height:21px}
  .tabs a.on{color:var(--a);background:var(--a-soft)}
  .main{margin:0;padding:16px 14px 92px}
  .top{gap:10px}
  .top .grow{display:none}
  .top h1{flex:1;white-space:nowrap}
  .top:has(.upd)::after{content:"";flex-basis:100%;order:1;margin-top:-10px}
  .top .upd{flex:1;order:3;text-align:right;font-size:12px}
  .top form{order:2}
  .tiles,.tiles.n6{grid-template-columns:repeat(6,minmax(0,1fr));gap:8px}
  .tile,.tiles.n6 .tile{grid-column:span 2;flex-direction:column;align-items:flex-start;gap:0;padding:10px 12px}
  .tiles.n6 .tile{padding:10px 9px}
  .tiles.n5 .tile:nth-child(n+4),.tiles.n2 .tile,.tiles.n4 .tile{grid-column:span 3}.tiles.n1 .tile{grid-column:span 6}
  .tile i{display:none}
  .tile b{font-size:22px}.tile span{font-size:12px}
  .nowgrid,.missgrid{grid-template-columns:minmax(0,1fr)}
  .now .body{gap:13px;padding:13px 13px 12px 16px}
  .now .body>.poster{width:82px}
  .now footer{padding-left:16px}
  .grid{grid-template-columns:repeat(3,minmax(0,1fr));gap:16px 10px}
  .film .links{flex-direction:column;gap:5px}
  form.then{grid-template-columns:minmax(0,3fr) minmax(0,2fr)}
  form.then .field:first-child{grid-column:1/-1}
  .toast{left:12px;right:12px;bottom:74px;transform:none;width:auto;max-width:none}
  .toast span{flex:1}
  .film p .logo{max-width:25px;margin-right:4px}.film p{font-size:11.5px;letter-spacing:-.01em}
  .logo~.cn{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
  .miss{gap:12px;padding:12px}.miss>.poster,.miss>.ph{width:88px}
  .out a{padding:8px 0}
  .chips.order{grid-template-columns:repeat(2,minmax(0,1fr))}
  .two{grid-template-columns:minmax(0,1fr)}
  .chips{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));width:100%}.chips a{padding:8px 4px;font-size:13px;text-align:center}
  .channels{grid-template-columns:repeat(2,minmax(0,1fr))}
  .savebar{bottom:62px}
  .savebar .btn{flex:1;min-height:46px}
  .savebar .note{display:none}
  .wizard .chips{grid-template-columns:repeat(2,minmax(0,1fr))}
  .wiznav .btn{flex:1;min-height:46px}.wiznav .grow{display:none}
}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}.spin{animation:none}*{transition:none!important}}
"""

SPRITE = """<svg class="sprite" aria-hidden="true">
<symbol id="i-tv" viewBox="0 0 24 24"><rect x="3" y="7" width="18" height="13" rx="2.5"/><path d="M8 3l4 4 4-4"/></symbol>
<symbol id="i-cal" viewBox="0 0 24 24"><rect x="3" y="4.5" width="18" height="16" rx="2.5"/><path d="M8 2.5v4M16 2.5v4M3 10h18"/></symbol>
<symbol id="i-week" viewBox="0 0 24 24"><rect x="3" y="4.5" width="18" height="16" rx="2.5"/><path d="M8 2.5v4M16 2.5v4M3 10h18M7.5 15h9"/></symbol>
<symbol id="i-past" viewBox="0 0 24 24"><path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1L3.5 8.5"/><path d="M3.5 3.5v5h5M12 7.5V12l3 2"/></symbol>
<symbol id="i-older" viewBox="0 0 24 24"><path d="M11 6l-7 6 7 6zM20 6l-7 6 7 6z"/></symbol>
<symbol id="i-miss" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7.5"/><path d="M20.5 20.5l-4-4M8 11h6"/></symbol>
<symbol id="i-heart" viewBox="0 0 24 24"><path d="M12 19.5C6.500 16 3.500 12.800 3.500 9.400a4.300 4.300 0 0 1 8.500-1 4.300 4.300 0 0 1 8.500 1c0 3.400-3 6.600-8.500 10.100z"/></symbol>
<symbol id="i-gear" viewBox="0 0 24 24"><circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v3M12 18.2v3M2.8 12h3M18.2 12h3M5.5 5.5l2.1 2.1M16.4 16.4l2.1 2.1M18.5 5.5l-2.1 2.1M7.6 16.4l-2.1 2.1"/></symbol>
<symbol id="i-refresh" viewBox="0 0 24 24"><path d="M20 11a8 8 0 0 0-14.5-3.5M4 4v4h4M4 13a8 8 0 0 0 14.5 3.5M20 20v-4h-4"/></symbol>
<symbol id="i-out" viewBox="0 0 24 24"><path d="M9 4H5a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M15 8l4 4-4 4M19 12H9"/></symbol>
<symbol id="i-film" viewBox="0 0 24 24"><rect x="3" y="3.5" width="18" height="17" rx="2.5"/><path d="M7.5 3.5v17M16.5 3.5v17M3 8h4.5M3 16h4.5M16.5 8H21M16.5 16H21M7.5 12h9"/></symbol>
<symbol id="i-alert" viewBox="0 0 24 24"><path d="M12 3.5L2.5 20h19zM12 10v4.5M12 17.5v.1"/></symbol>
<symbol id="i-server" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.1M7 16.5h.1"/></symbol>
<symbol id="i-rows" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="6" rx="2"/><rect x="3" y="14" width="18" height="6" rx="2"/></symbol>
<symbol id="i-antenna" viewBox="0 0 24 24"><path d="M12 13v8M8.5 21h7M7 14a7 7 0 0 1 0-10M17 4a7 7 0 0 1 0 10"/><circle cx="12" cy="9" r="2"/></symbol>
<symbol id="i-lock" viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/></symbol>
<symbol id="i-plus" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M12 8v8M8 12h8"/></symbol>
<symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></symbol>
<symbol id="i-hide" viewBox="0 0 24 24"><circle cx="12" cy="12" r="8.5"/><path d="M6 6l12 12"/></symbol>
</svg>"""

# The CSP in web.py lets this script through by the hash of its content; the browser runs no other one.
# One script for every language: its texts come from data- attributes.
JS = r"""
const all=s=>document.querySelectorAll(s),opened=Date.now(),q=document.getElementById('search'),words=document.body.dataset;
const ticked=document.getElementById('only'),picker=document.getElementById('picker');
document.body.classList.add('js');
// how many channels are ticked in the list that is shown
const count=()=>{const n=all('.channels:not([hidden]) input:checked').length;
for(const s of all('[data-count]'))s.textContent=s.dataset.count.replace('{}',n)};
if(picker)picker.addEventListener('change',count);
// channel search, and "Only selected"
if(q){q.oninput=()=>{const t=q.value.trim().toLowerCase();let n=0;
for(const l of all('.channels:not([hidden]) label'))n+=!(l.hidden=!l.textContent.toLowerCase().includes(t)
||!!(ticked&&ticked.checked)&&!l.querySelector('input').checked);
document.getElementById('none').hidden=n>0};
if(ticked)ticked.onchange=q.oninput;
q.onkeydown=ev=>{if(ev.key==='Enter')ev.preventDefault()}}
const hide=(name,value)=>{const i=document.createElement('input');i.type='hidden';i.name=name;i.value=value;return i};
// "Untick the missing ones" keeps the ticks as the list has them now
const untick=document.getElementById('untick');
if(untick)untick.onsubmit=()=>{for(const i of all('.channels input:checked'))untick.append(hide('channel',i.value))};
// TV guides: those of the chosen country only. Before another one is saved: which ticked channels it lacks,
// and what to do with them
const country=document.getElementById('country');
if(country){const link=document.getElementById('epg_url'),warn=document.getElementById('switched'),
picked=()=>(document.querySelector('input[name=guide]:checked')||{}).value,
note=warn&&warn.querySelector('span'),general=note&&note.textContent,back=warn&&warn.querySelector('button'),
choice=document.getElementById('gone'),list=document.querySelector('.channels'),
save=document.querySelector('.savebar .btn'),lacking=document.getElementById('lacking');
let asked=0,fresh=null;
// the form shows and sends one of two channel lists: the present one, or an unticked one of the new guide
const swap=on=>{for(const [l,off] of [[list,on],[fresh,!on]])if(l){l.hidden=off;
for(const i of l.querySelectorAll('input'))i.disabled=off}
if(q){q.oninput();q.placeholder=q.placeholder.replace(/\d+/,(on?fresh:list).childElementCount)}count()};
const radios=()=>choice.querySelectorAll('input[type=radio]'),hint=()=>choice.querySelector('p');
const act=()=>{const r=choice.querySelector('input[type=radio]:checked');
hint().textContent=r.dataset.hint;hint().classList.remove('bad');swap(r.value==='fresh')};
const reset=()=>{if(!choice)return;choice.hidden=true;for(const i of choice.querySelectorAll('input[type=hidden]'))i.remove();
for(const r of radios()){r.disabled=true;r.checked=r.value==='drop';r.parentNode.hidden=false}
if(fresh){swap(false);fresh.remove();fresh=null}};
const offer=r=>{fresh=document.createElement('div');fresh.className='channels';
for(const [value,name] of r.channels){const l=document.createElement('label'),i=document.createElement('input'),
s=document.createElement('span');l.className='check';i.type='checkbox';i.name='channel';i.value=value;
s.title=s.textContent=name;l.append(i,s);fresh.append(l)}
list.after(fresh);
for(const c of r.gone)choice.append(hide('lacked',c));
for(const x of radios()){x.disabled=false;x.onchange=act}
// unticking them all would leave nothing: not offered then
if(!r.left){const [drop,anew]=radios();drop.parentNode.hidden=true;anew.checked=true}
choice.hidden=false;act()};
const look=async(n,bring)=>{const data=new URLSearchParams();
for(const [k,v] of new FormData(warn.closest('form')))if(['token','guide','epg_url','channel'].includes(k))data.append(k,v);
note.textContent=warn.dataset.busy;save.disabled=true;
try{const r=await(await fetch('/guide-check',{method:'POST',body:data})).json();
if(n===asked){note.textContent=r.text;warn.classList.toggle('fine',r.ok);if(r.gone)offer(r);
if(bring&&!r.ok)warn.scrollIntoView({block:'nearest'})}}
catch{if(n===asked)note.textContent=warn.dataset.failed}
if(n===asked)save.disabled=false};
// ask: not while a link is being typed; bring: scroll to a warning, which can be off the screen
const check=(ask,bring)=>{const v=picked(),box=v==='receiver',fields=document.getElementById('box');if(fields)fields.hidden=!box;
document.getElementById('link').hidden=box||v==='plex'||v==='jellyfin';
if(!warn)return;const n=++asked,d=warn.dataset;
warn.hidden=!v||v===d.saved&&!(v==='own'&&link.value!==d.link);
note.textContent=general;warn.classList.remove('fine');save.disabled=false;reset();
if(lacking)lacking.hidden=!warn.hidden;
if(ask&&!warn.hidden)look(n,bring)};
const show=()=>{for(const l of all('.guides'))l.hidden=l.dataset.country!==country.value};
for(const h of all('.guides h3'))h.remove();
if(back){back.hidden=false;back.onclick=()=>{for(const r of all('input[name=guide]'))if(r.value===warn.dataset.saved){
r.checked=true;const g=r.closest('.guides');if(g){country.value=g.dataset.country;show()}}
link.value=warn.dataset.link;check()}}
// never an empty list by accident
if(warn)warn.closest('form').addEventListener('submit',ev=>{if(fresh&&!fresh.hidden&&!fresh.querySelector('input:checked')){
ev.preventDefault();hint().classList.add('bad');warn.scrollIntoView({block:'center'})}});
country.onchange=show;show();check(true);
for(const r of all('input[name=guide]'))r.onchange=()=>check(true,true);
link.oninput=()=>{document.getElementById('own').checked=true;check()};link.onchange=()=>check(true)}
// a Settings screen: the channels over the whole screen, and leaving with changes asks first
const form=document.querySelector('form[data-guard]');
if(form){const leave=document.getElementById('leave'),save=form.querySelector('.savebar .btn'),
up=document.querySelector('.back a').getAttribute('href');
let dirty=form.hasAttribute('data-dirty'),armed=false,pending=null,way=null;
const listed=()=>!!picker&&picker.classList.contains('open');
const openList=on=>{picker.classList.toggle('open',on);document.body.classList.toggle('locked',on)};
// with changes, one more step of history: "back" then lands on this screen and can ask
const arm=()=>{if(dirty&&!armed&&!listed()){history.pushState({guard:1},'');armed=true}};
const run=()=>{const f=pending;pending=null;if(f)f()};
const unarm=then=>{if(!armed)return then();armed=false;pending=then;history.back();setTimeout(run,700)};
const ask=(then,go)=>{way={then,go};if(!leave.open)leave.showModal()};
if(location.hash==='#channels')history.replaceState(null,'',location.pathname+location.search);
for(const a of all('[data-open]'))a.onclick=ev=>{ev.preventDefault();history.pushState({list:1},'','#channels');openList(true)};
for(const a of all('[data-close]'))a.onclick=ev=>{ev.preventDefault();history.back()};
document.addEventListener('keydown',ev=>{if(ev.key==='Escape'&&listed())history.back()});
const changed=ev=>{if(ev.target!==q&&ev.target!==ticked){dirty=true;arm()}};
form.addEventListener('input',changed);form.addEventListener('change',changed);form.addEventListener('click',arm);
addEventListener('popstate',()=>{if(pending)return run();const s=history.state||{};
if(picker&&!!s.list!==listed()){openList(!!s.list);if(!s.list)arm();return}
if(armed&&!s.guard&&!s.list){armed=false;if(dirty)ask(up,()=>history.back())}});
leave.onclick=ev=>{const what=ev.target.dataset.do;if(!what||!way)return;leave.close();
if(what==='save'&&!save.disabled){form.elements.then.value=way.then;form.requestSubmit()}
else if(what==='drop'){const go=way.go;dirty=false;unarm(go)}else arm()};
leave.addEventListener('cancel',()=>setTimeout(arm));
document.addEventListener('click',ev=>{const a=ev.target.closest('a[href]');
if(!dirty||!a||ev.defaultPrevented||a.target||ev.button||ev.metaKey||ev.ctrlKey||ev.shiftKey||a.getAttribute('href')[0]==='#')return;
ev.preventDefault();ask(a.pathname+a.hash,()=>location.href=a.href)});
// another form of the page (untick, restore, sign out) would leave the changes behind
document.addEventListener('submit',ev=>{const other=ev.target;if(other===form||!dirty)return;
ev.preventDefault();ev.stopImmediatePropagation();ask('',()=>other.submit())},true);
form.addEventListener('submit',ev=>{if(ev.defaultPrevented)return;
if(armed){ev.preventDefault();unarm(()=>form.requestSubmit());return}dirty=false});
addEventListener('beforeunload',ev=>{if(dirty){ev.preventDefault();ev.returnValue=''}})}
// a poster did not load: the other server, then the backing with the title
for(const i of all('.poster img')){const next=()=>{const u=i.dataset.next;if(u){delete i.dataset.next;i.src=u}else i.remove()};
i.addEventListener('error',next);if(i.complete&&!i.naturalWidth)next()}
// a station logo did not load: a circle with initials, or just the channel name
for(const i of all('.logo')){const bad=()=>{const s=document.createElement('span');s.className='chanmark';s.textContent=i.dataset.mark;
i.dataset.mark?i.replaceWith(s):i.remove()};i.addEventListener('error',bad);if(i.complete&&!i.naturalWidth)bad()}
// the progress bar moves on without reloading the page; same texts as left() in web.py
const fill=(text,value)=>(text||'{}').replace('{}',value);
const span=s=>{const m=Math.ceil(s/60),h=Math.floor(m/60);return[h?h+' h':'',m%60||!h?m%60+' min':''].filter(Boolean).join(' ')};
const tick=()=>{for(const c of all('.now[data-stop]')){const d=c.dataset,t=+d.now+(Date.now()-opened)/1000,a=+d.start,b=+d.stop,
p=Math.round(Math.min(1,Math.max(0,(t-a)/(b-a)))*100),bar=c.querySelector('.bar');
bar.setAttribute('aria-valuenow',p);bar.firstElementChild.style.setProperty('--p',p+'%');
c.querySelector('em').textContent=t<a?fill(words.soon,span(a-t)):t<b?fill(words.left,span(b-t)):words.over}};
setInterval(tick,20000);
// the server chosen under "More" goes to the front, on this device only
const prefer=kind=>{for(const o of all('.opener')){const main=o.querySelector(':scope>a'),more=o.querySelector('details'),
other=more&&more.querySelector('a[data-kind="'+kind+'"]');if(other){main.replaceWith(other);more.append(main);more.open=false}}};
const kept=()=>{try{return localStorage.getItem('opener')}catch{return null}};
if(kept())prefer(kept());
document.addEventListener('click',ev=>{const a=ev.target.closest('.opener details a');if(!a)return;const kind=a.dataset.kind;
try{localStorage.setItem('opener',kind)}catch{}setTimeout(()=>prefer(kind))});
// "Not interested" and "Undo" reload the page: stay where the reader was
for(const f of all('form[action="/hide"],form[action="/unhide"]'))f.addEventListener('submit',()=>{
try{sessionStorage.setItem('place',location.pathname+' '+scrollY)}catch{}});
try{const [path,y]=(sessionStorage.getItem('place')||'').split(' ');
if(path===location.pathname){sessionStorage.removeItem('place');scrollTo({top:+y,behavior:'instant'})}}catch{}
// back to the tab after a longer break: a fresh list
document.addEventListener('visibilitychange',()=>{if(document.hidden)return;tick();
if(document.querySelector('.upd')&&Date.now()-opened>300000)location.reload()});
"""
