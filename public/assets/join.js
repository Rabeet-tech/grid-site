// The application form's receipt, and the status page.
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };

  var join = $("join");
  if (join) {
    join.addEventListener("sent", function (e) {
      $("sent-name").textContent = e.detail.name.split(" ")[0];
      $("sent-code").textContent = e.detail.reference;
      $("sent-mark").innerHTML = "";
      $("sent-mark").appendChild(GRID.pattern(e.detail.reference));
      join.hidden = true; $("sent").hidden = false; $("sent").focus();
      window.scrollTo({ top: 0 });
    });
    $("copy").addEventListener("click", function () {
      var button = this;
      navigator.clipboard.writeText($("sent-code").textContent).then(function () { button.textContent = "Copied"; }, function () { button.textContent = "Select it to copy"; });
    });
  }

  var lookup = $("lookup");
  if (lookup) {
    var TEXT = {
      "new": ["Waiting for review", "A lead hasn't gone through it yet. There's nothing you need to do.", 0],
      interview: ["Let's talk", "We'd like a short conversation. A lead will contact you by email to set a time.", 1],
      accepted: ["You're in", "Welcome to G.R.I.D. Watch your email for how to get started.", 2],
      waitlist: ["On the waitlist", "We liked your application but don't have a place right now. We'll email you if one opens.", 2],
      rejected: ["Not this time", "We couldn't offer you a place in this round. Our events are open to you, and you can apply again next time.", 2]
    };
    var asked = null;
    lookup.addEventListener("submit", function () { asked = GRID.read(lookup); }, true);
    lookup.addEventListener("sent", function (e) {
      var d = e.detail, t = TEXT[d.status];
      $("r-who").textContent = d.name + ", applied " + new Date(d.created_at).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
      $("r-title").textContent = t[0]; $("r-text").textContent = t[1];
      Array.prototype.forEach.call($("r-track").children, function (li, i) { li.className = i < t[2] ? "done" : i === t[2] ? "here" : ""; });
      $("r-note").textContent = ""; $("withdraw").hidden = false; $("withdraw").textContent = "Withdraw and delete my application"; delete $("withdraw").dataset.sure;
      $("result").hidden = false; $("result").focus();
    });
    $("withdraw").addEventListener("click", function () {
      var button = this;
      if (!button.dataset.sure) { button.dataset.sure = "1"; button.textContent = "Press again to delete it for good"; return; }
      button.disabled = true;
      GRID.api("POST", "/applications/withdraw", asked).then(function (r) {
        button.disabled = false;
        if (!r.ok) { $("r-note").textContent = r.message; $("r-note").className = "form-note bad"; return; }
        button.hidden = true; $("r-title").textContent = "Deleted"; $("r-text").textContent = "Your application and everything in it are gone.";
      });
    });
  }
})();
