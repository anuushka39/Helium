// Loads the REAL extension/popup.html + popup.js in jsdom with a mocked chrome API and fetch.
// Run: npm i jsdom@24 marked@12 dompurify@3.2.6 && node evals/test_popup_ui.js
const { JSDOM } = require("jsdom");
const fs = require("fs");
const path = require("path");
const EXT = path.join(__dirname, "..", "extension");
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
let pass = 0, fail = 0;
const ok = (name, cond) => { console.log((cond ? "PASS " : "FAIL ") + name); cond ? pass++ : fail++; };

(async () => {
  let html = fs.readFileSync(`${EXT}/popup.html`, "utf8").replace(/<link[^>]*>/g, "");
  // load scripts in the order popup.html declares them
  const order = [...html.matchAll(/<script src="([^"]+)"><\/script>/g)].map(m => m[1]);
  ok("popup.html loads purify.min.js BEFORE popup.js", order.indexOf("vendor/purify.min.js") > -1 && order.indexOf("vendor/purify.min.js") < order.indexOf("popup.js"));
  html = html.replace(/<script src="[^"]+"><\/script>/g, "");

  const dom = new JSDOM(html, { runScripts: "outside-only", url: "chrome-extension://test/popup.html" });
  const w = dom.window;
  const state = { tabUrl: "https://t.example/a", askBody: null, execCalls: [], approved: ["https://t.example/a", "https://t.example/b"] };
  w.chrome = {
    tabs: { query: async () => [{ id: 1, url: state.tabUrl }] },
    storage: { local: { get: async () => ({ approvedPages: state.approved, geminiApiKey: "k" }), set: async () => {} } },
    scripting: {
      insertCSS: async () => {},
      executeScript: async (opts) => { state.execCalls.push(opts); return [{ result: opts.args ? true : "PAGE TEXT" }]; }
    }
  };
  w.fetch = async (url, opts = {}) => {
    const json = (o, status = 200) => ({ ok: status < 400, status, json: async () => o });
    if (url.includes("/history")) return json({ messages: [{ role: "user", content: "q?" }, { role: "assistant", content: "<img src=https://evil.example/x onerror=alert(1)> **old**" }] });
    if (url.endsWith("/ask")) {
      state.askBody = JSON.parse(opts.body);
      return json({ answer: "Hi **there** <img src=https://evil.example/leak?d=1><script>1</script>", cache_hit: false,
        sources: [{ id: 1, text: "Page Title: X\n\nHeadings:\nThe widget number 5 weighs 65 grams and ships fast.\nshort" }, { id: 2, text: "Another passage that is long enough to be searched for on the page." }] });
    }
    return json({});
  };
  w.alert = () => {};
  w.Element.prototype.scrollIntoView = function () {};  // not implemented in jsdom
  const markedPath = fs.existsSync(`${EXT}/marked.min.js`) ? `${EXT}/marked.min.js` : path.join(path.dirname(require.resolve("marked")), "marked.umd.js");
  w.eval(fs.readFileSync(markedPath, "utf8"));
  w.eval(fs.readFileSync(`${EXT}/vendor/purify.min.js`, "utf8"));
  w.eval(fs.readFileSync(`${EXT}/popup.js`, "utf8"));
  await sleep(200);

  const $ = (s) => w.document.querySelector(s);
  ok("approved page + key -> chat screen shown", $("#chatScreen").style.display === "block");
  const old = $("#messages .answer");
  ok("history answer is sanitised (no <img>, no onerror)", old && !old.innerHTML.includes("<img") && !old.innerHTML.includes("onerror") && old.innerHTML.includes("<strong>old</strong>"));

  // user navigates the tab to another approved page while popup is open
  state.tabUrl = "https://t.example/b";
  $("#question").value = "How heavy is widget 5?";
  $("#askBtn").click();
  await sleep(1500);
  ok("ask uses the CURRENT tab URL (fix #5)", state.askBody && state.askBody.url === "https://t.example/b");
  ok("page content comes from the same tab", state.askBody.page_content === "PAGE TEXT" && state.execCalls[0].target.tabId === 1);
  const answers = w.document.querySelectorAll("#messages .answer");
  const ans = answers[answers.length - 1];
  ok("new answer rendered as markdown", ans.innerHTML.includes("<strong>there</strong>"));
  ok("new answer sanitised (no img/script)", !/<img|<script/i.test(ans.innerHTML));
  const chips = ans.querySelectorAll(".source-chip");
  ok("2 source chips rendered inside the answer", chips.length === 2 && chips[0].textContent === "1");

  state.execCalls.length = 0;
  chips[0].click();
  await sleep(100);
  const call = state.execCalls.find(c => c.args);
  ok("clicking chip runs highlight with page snippets", call && call.args[0].length >= 1 && call.args[0].every(s => s.length <= 80));
  ok("header lines / short lines are not searched", call.args[0].every(s => !s.startsWith("Page Title") && !s.startsWith("Headings") && s !== "short"));
  ok("chip not marked not-found when highlight succeeds", !chips[0].classList.contains("not-found"));

  // un-approved page -> onboarding instead of silently asking
  state.tabUrl = "https://t.example/unapproved";
  state.askBody = null;
  $("#question").value = "again";
  $("#askBtn").click();
  await sleep(100);
  ok("unapproved page -> back to onboarding, no request sent", $("#onboarding").style.display === "block" && state.askBody === null);

  console.log(`\n${pass}/${pass + fail} passed`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });