// One label for every money figure Vigil draws (2026-12-03; the owner's section 18: "clearly distinguish historical,
// simulated, hypothetical, actual entry fees, actual winnings, real financial performance"). Four kinds, one
// meaning each, used by the learning record (dfslearn.js), the postgame (dfspost.js), the Pick 6 ledger
// (pick6log.js), the crypto paper positions (crypto.js) and the budget card (budget.js):
//
//   real        REAL MONEY  your own money: what you typed in the bet log, or your entries read off your own
//                           DraftKings exports (fees paid, winnings at DraftKings' payout table)
//   paper       PAPER       hypothetical: as if a lineup were entered or a position bought; no money moved
//   simulated   SIMULATED   computed from simulated games against a modelled field (a board's EV, ROI, claims)
//   historical  HISTORICAL  real past figures that are not your money (a contest's fee, its first prize)
//
// vigilMoneyTag(kind) is the visible chip a section carries (a phone has no hover). vigilMoney(text, kind) wraps an
// amount the caller has already formatted: data-money names its kind and the title says it in words. A DraftKings
// SALARY is a cap unit, not money: vigilSalary(text) marks it so nobody reads it as dollars spent. Loaded before
// every script that uses it; every string escaped.
const VIGIL_MONEY = {
  real: { tag: "REAL MONEY", what: "Real money: your own entry fees and winnings, as you typed them in the bet log or as your DraftKings exports show them." },
  paper: { tag: "PAPER", what: "Paper (hypothetical): as if entered or bought. No money moved." },
  simulated: { tag: "SIMULATED", what: "Simulated: computed from simulated games against a modelled field; what the model expects if the model is right." },
  historical: { tag: "HISTORICAL", what: "Historical: a real past figure from DraftKings or Kalshi that is not your money (a contest's fee, its prizes)." },
};
function _vmEsc(x) {
  return String(x == null ? "" : x).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
// An unknown kind is drawn as "UNLABELLED", never as one of the four: a guard holds every call site to a known kind.
function _vmKind(kind) { return VIGIL_MONEY[kind] ? kind : "unlabelled"; }
function vigilMoneyTag(kind) {
  const k = _vmKind(kind), m = VIGIL_MONEY[k] || { tag: "UNLABELLED", what: "A money figure with no label." };
  return `<span class="money-tag money-tag-${k}" title="${_vmEsc(m.what)}">${_vmEsc(m.tag)}</span>`;
}
function vigilMoney(text, kind) {
  const k = _vmKind(kind), m = VIGIL_MONEY[k] || { what: "A money figure with no label." };
  return `<span class="money money-${k}" data-money="${k}" title="${_vmEsc(m.what)}">${_vmEsc(text)}</span>`;
}
function vigilSalary(text) {
  return `<span class="money-salary" data-salary="1" title="DraftKings salary: the lineup's cap units, not money.">${_vmEsc(text)}</span>`;
}
