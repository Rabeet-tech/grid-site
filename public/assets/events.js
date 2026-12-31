// Registering for an event, and giving a ticket back.
(function () {
  "use strict";
  var form = document.getElementById("register");
  if (form) form.addEventListener("sent", function (e) { location.href = "/ticket/" + encodeURIComponent(e.detail.code); });

  var cancel = document.getElementById("cancel");
  if (cancel) cancel.addEventListener("click", function () {
    if (!cancel.dataset.sure) { cancel.dataset.sure = "1"; cancel.textContent = "Press again to give up your place"; return; }
    cancel.disabled = true;
    GRID.api("POST", "/tickets/" + encodeURIComponent(cancel.dataset.code) + "/cancel").then(function (r) {
      if (r.ok) return location.reload();
      cancel.disabled = false;
      var note = document.getElementById("cancel-note"); note.textContent = r.message; note.className = "form-note bad";
    });
  });
})();
