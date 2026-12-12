/* Site-wide polish (every page). Visual only: the site works without it. */
(function () {
  "use strict";

  /* Covers fade in once loaded; a broken cover falls back to the "Cover" placeholder. */
  function reveal(img) { img.classList.add("is-loaded"); }
  function broken(img) {
    var cover = img.closest(".cover");
    img.remove();
    if (cover) cover.textContent = "Cover";
  }
  document.querySelectorAll(".cover img").forEach(function (img) {
    if (img.complete) {
      if (img.naturalWidth) reveal(img); else broken(img);
    } else {
      img.addEventListener("load", function () { reveal(img); }, { once: true });
      img.addEventListener("error", function () { broken(img); }, { once: true });
    }
  });

  /* Stagger entrance animations: each child gets its index as --i (see motion.css). */
  document.querySelectorAll(".diary > .diary__inner,.auth__form, .book-grid, .carousel__track, .shelf-grid, .review-list, .chips, .genres, .book-info, .current__body")
    .forEach(function (list) {
      Array.prototype.forEach.call(list.children, function (child, i) {
        child.style.setProperty("--i", i);
      });
    });

  /* Review boxes: "123 / 3000" under the box. It turns gold in the last 10%
     and red at the limit (the box's maxlength stops typing there). */
  document.querySelectorAll(".char-count[data-count-for]").forEach(function (counter) {
    var box = document.getElementById(counter.dataset.countFor);
    if (!box) return;
    var max = Number(box.getAttribute("maxlength")) || 0;
    function update() {
      var used = box.value.length;
      counter.textContent = used.toLocaleString() + " / " + max.toLocaleString();
      counter.classList.toggle("is-near", used >= max * 0.9 && used < max);
      counter.classList.toggle("is-full", used >= max);
    }
    box.addEventListener("input", update);
    update();
    // "New review" empties the box from script, which fires no "input" event
    document.addEventListener("click", function (e) {
      if (e.target.closest("[data-review-new]")) setTimeout(update, 0);
    });
  });

  /* Feedback: the message label and hint follow the chosen type (the wording lives
     in the template's data-label / data-hint), and "Which page?" shows for bugs only.
     A hidden page box is not cleared, so switching back keeps what was typed;
     the server ignores it unless the report is a bug. */
  var reportForm = document.getElementById("report-form");
  if (reportForm) {
    var where = document.getElementById("report-where");
    var label = document.getElementById("report-label");
    var message = document.getElementById("report-message");
    var showKind = function () {
      var picked = reportForm.querySelector("input[name=kind]:checked");
      if (!picked) return;
      where.hidden = picked.value !== "bug";
      label.textContent = picked.dataset.label;
      message.placeholder = picked.dataset.hint;
    };
    reportForm.querySelectorAll("input[name=kind]").forEach(function (radio) {
      radio.addEventListener("change", showKind);
    });
    showKind();
  }

  /* Profile picture: send the form as soon as a file is picked (no separate "Upload" click). */
  document.querySelectorAll(".avatar-form input[type=file]").forEach(function (input) {
    input.addEventListener("change", function () {
      if (!input.files.length) return;
      var label = input.form.querySelector("label");
      if (label) label.textContent = "Uploading…";
      input.form.submit();
    });
  });

  /* Profile stats: "This year / All time" applies as soon as it's clicked
     (without JavaScript a "Show" button appears instead). */
  document.querySelectorAll("form[data-autosubmit]").forEach(function (form) {
    form.addEventListener("change", function () { form.submit(); });
  });

  /* Shelf filters apply as soon as you pick an option. */
  document.querySelectorAll(".filters .filters__select").forEach(function (select) {
    select.addEventListener("change", function () { select.form.submit(); });
  });

  /* Carousels: arrows page through the row; edges fade where there is more to see. */
  var smooth = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  document.querySelectorAll("[data-carousel]").forEach(function (root) {
    var track = root.querySelector(".carousel__track");
    var prev = root.querySelector("[data-carousel-prev]");
    var next = root.querySelector("[data-carousel-next]");
    function update() {
      var max = track.scrollWidth - track.clientWidth;
      var atStart = track.scrollLeft <= 1;
      var atEnd = track.scrollLeft >= max - 1;
      prev.disabled = atStart;
      next.disabled = atEnd;
      root.classList.toggle("can-left", !atStart);
      root.classList.toggle("can-right", !atEnd);
      root.classList.toggle("is-static", max <= 1);
    }
    function page(dir) {
      track.scrollBy({ left: dir * track.clientWidth * 0.85, behavior: smooth ? "smooth" : "auto" });
    }
    prev.addEventListener("click", function () { page(-1); });
    next.addEventListener("click", function () { page(1); });
    track.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();
  });

  /* Book description: clamped until "More" is tapped. On phones it shows one line;
     on desktop it shows as many lines as fit above the catalog rating, which lines
     up with "Your rating" in the left column. */
  var moreBtn = document.querySelector(".book__more");
  if (moreBtn) {
    var desc = document.getElementById("book-desc");
    var shelf = document.querySelector(".book-hero .shelf");
    var rating = document.querySelector(".book-hero .rating");
    var phone = window.matchMedia("(max-width: 760px)");

    var fitDesc = function () {
      if (phone.matches || !shelf) { desc.style.removeProperty("--desc-lines"); desc.classList.remove("is-fit"); return; }
      var lineH = parseFloat(getComputedStyle(desc).lineHeight) || 28;
      var below = rating ? rating.offsetHeight + 25 : 0;   // rating block incl. its padding and bottom margin
      var room = shelf.getBoundingClientRect().bottom - desc.getBoundingClientRect().top - below;
      var wasClamped = desc.classList.contains("is-clamped");
      desc.classList.remove("is-clamped");
      var full = desc.scrollHeight;
      if (wasClamped) desc.classList.add("is-clamped");
      if (full <= room) {                                   // everything fits: no button needed
        moreBtn.classList.remove("is-needed");
        desc.style.setProperty("--desc-lines", "999");
        desc.classList.add("is-fit");                       // nothing hidden, so no fade either
        return;
      }
      desc.classList.remove("is-fit");
      moreBtn.classList.add("is-needed");
      var moreH = moreBtn.offsetHeight + 6;
      desc.style.setProperty("--desc-lines", String(Math.max(3, Math.floor((room - moreH) / lineH))));
    };

    /* Unroll / fold with a height animation. Line clamping can't be animated, so the
       text is unclamped while it moves and the clamp goes back on once it has folded. */
    var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    var running = null;
    moreBtn.addEventListener("click", function () {
      var opening = desc.classList.contains("is-clamped") || desc.classList.contains("is-closing");
      var from = desc.getBoundingClientRect().height;
      var to;
      if (running) { running.cancel(); running = null; }
      desc.classList.remove("is-closing");
      if (opening) {
        desc.classList.remove("is-clamped");
        to = desc.scrollHeight;
      } else {
        desc.classList.add("is-clamped");                 // measure the folded height...
        to = desc.getBoundingClientRect().height;
        desc.classList.remove("is-clamped");              // ...but keep the full text while it folds
        desc.classList.add("is-closing");
      }
      moreBtn.firstChild.textContent = opening ? "Less" : "More";
      moreBtn.setAttribute("aria-expanded", String(opening));

      var done = function () {
        running = null;
        desc.style.overflow = "";
        if (!opening) { desc.classList.remove("is-closing"); desc.classList.add("is-clamped"); }
      };
      // folding a long text from far down: bring the start of it back into view
      if (!opening && desc.getBoundingClientRect().top < 0) {
        desc.scrollIntoView({ behavior: reduceMotion.matches ? "auto" : "smooth", block: "start" });
      }
      if (reduceMotion.matches || !desc.animate) { done(); return; }
      desc.style.overflow = "hidden";
      var ms = Math.min(700, Math.max(320, Math.abs(to - from) * 0.6));
      running = desc.animate([{ height: from + "px" }, { height: to + "px" }],
                             { duration: ms, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
      running.onfinish = done;
    });
    fitDesc();
    requestAnimationFrame(function () { requestAnimationFrame(function () { desc.classList.add("is-ready"); }); });
    window.addEventListener("resize", fitDesc);
    window.addEventListener("load", fitDesc);
    if (document.fonts) document.fonts.ready.then(fitDesc);
  }

  /* Edit profile -> Colours: show the theme straight away, then save it. */
  document.querySelectorAll(".theme-card input").forEach(function (input) {
    input.addEventListener("change", function () {
      if (input.value === "default") delete document.documentElement.dataset.theme;
      else document.documentElement.dataset.theme = input.value;
      input.form.submit();
    });
  });

  /* Nav gets a shadow once the page scrolls under it. */
  var nav = document.querySelector(".nav");
  if (nav) {
    var onScroll = function () { nav.classList.toggle("is-scrolled", window.scrollY > 4); };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  /* Add a missing book -> cover drop zone. The zone is a <label>, so clicking it (or
     tabbing to it) already opens the file picker without JavaScript; this adds dragging
     a file onto it and the preview. A wrong type or size is said in the hint under the
     zone (forms.MissingBookForm checks both again on the server). */
  var drop = document.getElementById("drop");
  if (drop) {
    var coverInput = document.getElementById("cover");
    var preview = document.getElementById("drop-preview");
    var dropMsg = document.getElementById("drop-msg");
    var defaultMsg = dropMsg.textContent;
    var MAX_BYTES = 2 * 1024 * 1024;

    var showFile = function (file) {
      if (!file) return;
      var problem = !/^image\/(jpeg|png)$/.test(file.type) ? "Please choose a JPG or PNG."
                  : file.size > MAX_BYTES ? "That image is over 2 MB." : "";
      dropMsg.classList.toggle("is-error", !!problem);
      if (problem) {
        dropMsg.textContent = problem;
        coverInput.value = "";                  // don't send a file we know is refused
        preview.hidden = true;
        drop.classList.remove("has-file");
        return;
      }
      dropMsg.textContent = file.name + " \u00b7 click the cover to change it";
      preview.src = URL.createObjectURL(file);
      preview.hidden = false;
      drop.classList.add("has-file");
    };

    coverInput.addEventListener("change", function () {
      if (coverInput.files[0]) showFile(coverInput.files[0]);
      else { dropMsg.textContent = defaultMsg; dropMsg.classList.remove("is-error"); }
    });
    ["dragenter", "dragover"].forEach(function (type) {
      drop.addEventListener(type, function (e) { e.preventDefault(); drop.classList.add("is-over"); });
    });
    ["dragleave", "drop"].forEach(function (type) {
      drop.addEventListener(type, function () { drop.classList.remove("is-over"); });
    });
    drop.addEventListener("drop", function (e) {
      e.preventDefault();
      var file = e.dataTransfer.files[0];
      if (!file) return;
      coverInput.files = e.dataTransfer.files;   // so the form sends it
      showFile(file);
    });
  }

  /* Flash messages: click to dismiss; success messages fold away by themselves. */
  function dismiss(li) {
    li.classList.add("is-leaving");
    li.addEventListener("transitionend", function () { li.remove(); }, { once: true });
  }
  document.querySelectorAll(".messages li").forEach(function (li) {
    li.title = "Dismiss";
    li.addEventListener("click", function () { dismiss(li); });
    if (li.classList.contains("success")) setTimeout(function () { dismiss(li); }, 3500);
  });
})();
