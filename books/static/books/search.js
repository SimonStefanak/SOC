/* Search suggestions: a dropdown under the search box that fills as you type.
   It asks search_suggest (views.py) for up to two authors, two series and six books, with the same
   accent and typo tolerance as the search page. Keyboard: arrow keys move through the
   items, Enter opens the highlighted one (or searches as usual), Esc closes. */
(function () {
  var form = document.querySelector(".search-form[data-suggest-url]");
  if (!form) return;
  var input = form.querySelector("input[name=q]");
  var box = document.getElementById("search-suggest");
  var url = form.getAttribute("data-suggest-url");
  var timer = null, request = null, items = [], active = -1, lastQuery = null;

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;     // text only: titles can never inject HTML
    return node;
  }

  function open(isOpen) {
    box.hidden = !isOpen;
    input.setAttribute("aria-expanded", isOpen ? "true" : "false");
    if (!isOpen) setActive(-1);
  }

  function setActive(index) {
    items.forEach(function (item, i) { item.classList.toggle("is-active", i === index); item.setAttribute("aria-selected", i === index ? "true" : "false"); });
    active = index;
    if (index >= 0) {
      input.setAttribute("aria-activedescendant", items[index].id);
      items[index].scrollIntoView({ block: "nearest" });
    } else {
      input.removeAttribute("aria-activedescendant");
    }
  }

  function option(href, extraClass) {
    var link = el("a", "suggest__item" + (extraClass ? " " + extraClass : ""));
    link.href = href;
    link.id = "suggest-" + items.length;
    link.setAttribute("role", "option");
    link.tabIndex = -1;
    items.push(link);
    return link;
  }

  function render(data, query) {
    box.textContent = "";
    items = [];
    var authors = data.authors || [];
    if (!data.books.length && !data.series.length && !authors.length) { open(false); return; }

    if (data.corrected) {
      var fix = el("p", "suggest__fix", "Showing results for ");
      fix.appendChild(el("strong", null, data.corrected));
      box.appendChild(fix);
    }
    // authors and series open their own page with all their books
    authors.forEach(function (a) {
      var link = option(a.url, "suggest__item--series suggest__item--author");
      var icon = el("span", "suggest__icon");
      icon.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M5 20a7 7 0 0 1 14 0"/></svg>';
      link.appendChild(icon);
      var text = el("span", "suggest__text");
      text.appendChild(el("span", "suggest__title", a.name));
      text.appendChild(el("span", "suggest__meta", "Author · " + a.books + " book" + (a.books === 1 ? "" : "s")));
      link.appendChild(text);
      box.appendChild(link);
    });
    data.series.forEach(function (s) {
      var link = option(s.url, "suggest__item--series");
      var icon = el("span", "suggest__icon");
      icon.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4h4v16H5zM10 4h4v16h-4zM15.5 4.6l3.8-1 3.7 15.3-3.8 1z"/></svg>';
      link.appendChild(icon);
      var text = el("span", "suggest__text");
      text.appendChild(el("span", "suggest__title", s.name));
      text.appendChild(el("span", "suggest__meta", "Series · " + s.books + " book" + (s.books === 1 ? "" : "s")));
      link.appendChild(text);
      box.appendChild(link);
    });
    data.books.forEach(function (b) {
      var link = option(b.url);
      var cover = el("span", "suggest__cover");
      if (b.cover) { var img = el("img"); img.src = b.cover; img.alt = ""; img.loading = "lazy"; cover.appendChild(img); }
      link.appendChild(cover);
      var text = el("span", "suggest__text");
      text.appendChild(el("span", "suggest__title", b.title));
      var meta = b.author + (b.year ? " · " + b.year : "");
      text.appendChild(el("span", "suggest__meta", meta));
      if (b.series) text.appendChild(el("span", "suggest__meta suggest__meta--series", b.series));
      link.appendChild(text);
      box.appendChild(link);
    });
    if (data.total > data.books.length) {
      var all = option("?q=" + encodeURIComponent(query), "suggest__item--all");
      all.textContent = "See all " + data.total + " results";
      box.appendChild(all);
    }
    open(true);
  }

  function fetchSuggestions() {
    var query = input.value.trim();
    if (query === lastQuery) { if (items.length) open(true); return; }
    lastQuery = query;
    if (request) request.abort();
    if (query.length < 2) { open(false); return; }
    request = new AbortController();
    fetch(url + "?q=" + encodeURIComponent(query), { signal: request.signal, headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (data && input.value.trim() === query) render(data, query); })
      .catch(function () {});   // aborted by a newer keystroke, or offline: no dropdown
  }

  input.addEventListener("input", function () {
    clearTimeout(timer);
    timer = setTimeout(fetchSuggestions, 150);     // wait for a short pause in typing
  });
  input.addEventListener("focus", function () { if (items.length && input.value.trim() === lastQuery) open(true); });

  input.addEventListener("keydown", function (e) {
    if (box.hidden) {
      if (e.key === "ArrowDown" && items.length) { open(true); setActive(0); e.preventDefault(); }
      return;
    }
    if (e.key === "ArrowDown") { setActive((active + 1) % items.length); e.preventDefault(); }
    else if (e.key === "ArrowUp") { setActive(active <= 0 ? items.length - 1 : active - 1); e.preventDefault(); }
    else if (e.key === "Escape") { open(false); e.preventDefault(); }
    else if (e.key === "Enter" && active >= 0) { e.preventDefault(); window.location.href = items[active].href; }
  });

  // close when you click or tab anywhere else
  document.addEventListener("pointerdown", function (e) { if (!form.contains(e.target)) open(false); });
  form.addEventListener("focusout", function (e) { if (!form.contains(e.relatedTarget)) open(false); });
  box.addEventListener("pointermove", function (e) {
    var item = e.target.closest(".suggest__item");
    if (item) setActive(items.indexOf(item));
  });
})();
