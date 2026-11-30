"use strict";
/* Port of the parts of Python's difflib used here (SequenceMatcher.ratio and get_close_matches),
   written to give the same answers as CPython for the same inputs. */
(function () {
  class SequenceMatcher {
    constructor(a = "", b = "") { this.a = this.b = null; this.setSeqs(a, b); }
    setSeqs(a, b) { this.setSeq1(a); this.setSeq2(b); }
    setSeq1(a) { if (a === this.a) return; this.a = a; this.matchingBlocks = null; }
    setSeq2(b) {
      if (b === this.b) return;
      this.b = b; this.matchingBlocks = null; this.fullbcount = null;
      this._chainB();
    }
    _chainB() {
      const b = this.b, b2j = new Map();
      for (let i = 0; i < b.length; i++) {
        const c = b[i];
        if (!b2j.has(c)) b2j.set(c, []);
        b2j.get(c).push(i);
      }
      const n = b.length;
      if (n >= 200) {  // autojunk: drop very common characters from the index
        const ntest = Math.floor(n / 100) + 1;
        for (const [c, idxs] of [...b2j]) if (idxs.length > ntest) b2j.delete(c);
      }
      this.b2j = b2j;
    }
    findLongestMatch(alo, ahi, blo, bhi) {
      const a = this.a, b = this.b, b2j = this.b2j;
      let besti = alo, bestj = blo, bestsize = 0, j2len = new Map();
      for (let i = alo; i < ahi; i++) {
        const newj2len = new Map(), js = b2j.get(a[i]) || [];
        for (const j of js) {
          if (j < blo) continue;
          if (j >= bhi) break;
          const k = (j2len.get(j - 1) || 0) + 1;
          newj2len.set(j, k);
          if (k > bestsize) { besti = i - k + 1; bestj = j - k + 1; bestsize = k; }
        }
        j2len = newj2len;
      }
      // no junk function, so only the "extend with equal non-junk elements" steps apply
      while (besti > alo && bestj > blo && a[besti - 1] === b[bestj - 1]) { besti--; bestj--; bestsize++; }
      while (besti + bestsize < ahi && bestj + bestsize < bhi && a[besti + bestsize] === b[bestj + bestsize]) bestsize++;
      return [besti, bestj, bestsize];
    }
    getMatchingBlocks() {
      if (this.matchingBlocks) return this.matchingBlocks;
      const la = this.a.length, lb = this.b.length, queue = [[0, la, 0, lb]], blocks = [];
      while (queue.length) {
        const [alo, ahi, blo, bhi] = queue.pop();
        const [i, j, k] = this.findLongestMatch(alo, ahi, blo, bhi);
        if (k) {
          blocks.push([i, j, k]);
          if (alo < i && blo < j) queue.push([alo, i, blo, j]);
          if (i + k < ahi && j + k < bhi) queue.push([i + k, ahi, j + k, bhi]);
        }
      }
      blocks.sort((x, y) => x[0] - y[0] || x[1] - y[1] || x[2] - y[2]);
      let i1 = 0, j1 = 0, k1 = 0;
      const out = [];
      for (const [i2, j2, k2] of blocks) {
        if (i1 + k1 === i2 && j1 + k1 === j2) k1 += k2;
        else { if (k1) out.push([i1, j1, k1]); i1 = i2; j1 = j2; k1 = k2; }
      }
      if (k1) out.push([i1, j1, k1]);
      out.push([la, lb, 0]);
      return (this.matchingBlocks = out);
    }
    ratio() {
      const m = this.getMatchingBlocks().reduce((s, x) => s + x[2], 0);
      return calc(m, this.a.length + this.b.length);
    }
    quickRatio() {
      if (!this.fullbcount) {
        this.fullbcount = new Map();
        for (const c of this.b) this.fullbcount.set(c, (this.fullbcount.get(c) || 0) + 1);
      }
      const avail = new Map();
      let matches = 0;
      for (const c of this.a) {
        const n = avail.has(c) ? avail.get(c) : this.fullbcount.get(c) || 0;
        avail.set(c, n - 1);
        if (n > 0) matches++;
      }
      return calc(matches, this.a.length + this.b.length);
    }
    realQuickRatio() {
      const la = this.a.length, lb = this.b.length;
      return calc(Math.min(la, lb), la + lb);
    }
  }
  const calc = (m, len) => (len ? (2.0 * m) / len : 1.0);

  /** Best matches for word among possibilities (like difflib.get_close_matches). */
  function getCloseMatches(word, possibilities, n = 3, cutoff = 0.6) {
    const s = new SequenceMatcher();
    s.setSeq2(word);
    const result = [];
    for (const x of possibilities) {
      s.setSeq1(x);
      if (s.realQuickRatio() >= cutoff && s.quickRatio() >= cutoff && s.ratio() >= cutoff) result.push([s.ratio(), x]);
    }
    // heapq.nlargest on (score, x): ties go to the larger string
    result.sort((p, q) => q[0] - p[0] || (q[1] > p[1] ? 1 : q[1] < p[1] ? -1 : 0));
    return result.slice(0, n).map((r) => r[1]);
  }

  Object.assign(BB2, { SequenceMatcher, getCloseMatches });
})();
