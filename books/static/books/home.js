/* Homepage "Currently reading" card: review, rating stars and heart.
   Each change is saved in the background to books.views.quick_update,
   which only touches the field that was sent. */
(function () {
  "use strict";

  var box = document.querySelector("[data-quick-url]");
  if (!box) return; // nothing being read, or logged out

  var url = box.dataset.quickUrl;
  var csrf = box.querySelector("[name=csrfmiddlewaretoken]").value;
  var msg = box.querySelector(".shelf__msg");
  var msgTimer;

  function showMessage(text, isError) {
    clearTimeout(msgTimer);
    msg.textContent = text;
    msg.classList.toggle("is-error", !!isError);
    msg.classList.add("is-shown");
    if (!isError) msgTimer = setTimeout(function () { msg.classList.remove("is-shown"); }, 1600);
  }

  function save(fields, keepalive) {
    var data = new FormData();
    data.append("csrfmiddlewaretoken", csrf);
    Object.keys(fields).forEach(function (key) { data.append(key, fields[key]); });
    return fetch(url, {
      method: "POST",
      body: data,
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin",
      keepalive: !!keepalive          // lets a last review save finish while the page unloads
    })
      .then(function (res) { return res.json(); })
      .then(function (json) {
        if (json.ok) showMessage("✓ Saved");
        else showMessage(json.errors.join(" "), true);
      })
      .catch(function () { if (!keepalive) showMessage("Couldn't save. Check your connection.", true); });
  }

  // Replay a one-off animation class (motion.css), optionally after a delay
  function pop(el, delay) {
    delay = delay || 0;
    clearTimeout(el._popTimer);
    el.classList.remove("is-pop");
    void el.offsetWidth;
    el.querySelector("svg").style.animationDelay = delay + "ms";
    el.classList.add("is-pop");
    el._popTimer = setTimeout(function () { el.classList.remove("is-pop"); }, delay + 700);
  }

  // the card is a <form> for its markup only: every field saves on its own
  box.addEventListener("submit", function (e) { e.preventDefault(); });

  /* ---------- rating stars ---------- */
  var stars = Array.prototype.slice.call(box.querySelectorAll(".rate__star"));
  var rating = Number(box.dataset.rating) || 0;


  /* Half stars: the left half of a star means x.5, the right half a whole star.
     Keyboard: Enter/Space on a star gives the whole star, arrow keys move by half. */
  function starValue(star, event) {
    var value = Number(star.dataset.value);
    // a keyboard "click" (Enter/Space) has no pointer position: whole star
    var fromKeyboard = event && event.type === "click" && event.detail === 0;
    if (event && !fromKeyboard && typeof event.clientX === "number") {
      var box = star.getBoundingClientRect();
      if (event.clientX - box.left < box.width / 2) value -= 0.5;
    }
    return value;
  }
  function paintStars(upTo) {
    stars.forEach(function (s) {
      var v = Number(s.dataset.value);
      s.classList.toggle("is-on", v <= upTo);
      s.classList.toggle("is-half", v - 0.5 === upTo);
    });
  }

  function setRating(next) {
    rating = next;
    stars.forEach(function (s) { s.setAttribute("aria-pressed", String(Number(s.dataset.value) === rating)); });
    paintStars(rating);
    stars.forEach(function (s, i) { if (i < Math.ceil(rating)) pop(s, i * 45); });
    save({ rating: rating || "" });
  }

  stars.forEach(function (star) {
    star.addEventListener("mousemove", function (e) { paintStars(starValue(star, e)); });
    star.addEventListener("mouseleave", function () { paintStars(rating); });
    star.addEventListener("click", function (e) {
      var value = starValue(star, e);
      setRating(rating === value ? 0 : value);   // the same value again clears it
    });
    star.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      setRating(Math.min(5, Math.max(0, rating + (e.key === "ArrowRight" ? 0.5 : -0.5))));
    });
  });

  /* ---------- heart ---------- */
  var like = box.querySelector(".like");
  like.addEventListener("click", function () {
    var on = like.getAttribute("aria-pressed") !== "true";
    like.setAttribute("aria-pressed", String(on));
    pop(like);
    save({ favorite: on ? "true" : "false" });
  });

  /* ---------- review: saves shortly after you stop typing ---------- */
  var review = box.querySelector("textarea");
  var savedText = review.value;
  var typingTimer;

  function saveReview(keepalive) {
    clearTimeout(typingTimer);
    if (review.value === savedText) return;
    savedText = review.value;
    save({ review_text: review.value }, keepalive);
  }

  review.addEventListener("input", function () {
    clearTimeout(typingTimer);
    typingTimer = setTimeout(saveReview, 900);
  });
  review.addEventListener("blur", function () {
    saveReview();
    review.classList.toggle("is-saved", review.value.trim() !== "");   // grey bubble once it's saved
  });
  // leaving the page (e.g. "Mark as finished" or "Book page") with unsaved typing
  window.addEventListener("pagehide", function () { saveReview(true); });
})();
