// Poll each open daemon request shown on the page; reload once it has finished
// so the page shows fresh data and the request's message.
(function () {
  var POLL_MS = 2000;

  function poll(el) {
    var url = el.getAttribute('data-request-status-url');
    var label = el.querySelector('[data-request-status-label]');
    fetch(url, {headers: {'Accept': 'application/json'}, credentials: 'same-origin'})
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) { return; }
        if (!data.open) { location.reload(); return; }
        if (label) { label.textContent = data.label + (data.progress ? ' · ' + data.progress : ''); }
        setTimeout(function () { poll(el); }, POLL_MS);
      })
      .catch(function () { setTimeout(function () { poll(el); }, POLL_MS * 5); });
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('[data-request-status-url]').forEach(function (el) {
      setTimeout(function () { poll(el); }, POLL_MS);
    });
  });
})();
