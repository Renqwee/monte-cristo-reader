(function () {
  var KEY = "mc-theme";
  var saved = localStorage.getItem(KEY);
  if (saved) document.documentElement.setAttribute("data-theme", saved);
  else if (window.matchMedia("(prefers-color-scheme: dark)").matches)
    document.documentElement.setAttribute("data-theme", "dark");

  document.addEventListener("DOMContentLoaded", function () {
    var toggle = document.getElementById("theme-toggle");
    if (toggle) toggle.addEventListener("click", function () {
      var next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem(KEY, next);
    });

    var storyBtn = document.getElementById("story-btn");
    var overlay = document.getElementById("story-overlay");
    if (storyBtn && overlay) {
      var closeBtn = document.getElementById("story-close");
      var moreBtn = document.getElementById("story-more");
      var rest = document.getElementById("story-rest");

      var openStory = function () {
        overlay.hidden = false;
        document.body.style.overflow = "hidden";
        if (closeBtn) closeBtn.focus();
      };
      var closeStory = function () {
        overlay.hidden = true;
        document.body.style.overflow = "";
        storyBtn.focus();
      };

      storyBtn.addEventListener("click", openStory);
      if (closeBtn) closeBtn.addEventListener("click", closeStory);
      overlay.addEventListener("click", function (e) {
        if (e.target === overlay) closeStory();
      });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && !overlay.hidden) closeStory();
      });
      if (moreBtn && rest) {
        moreBtn.addEventListener("click", function () {
          rest.hidden = false;
          moreBtn.parentNode.removeChild(moreBtn);
        });
      }
    }

    var bar = document.getElementById("scroll-bar");
    if (bar) {
      var track = function () {
        var h = document.documentElement.scrollHeight - window.innerHeight;
        bar.style.width = (h > 0 ? (window.scrollY / h) * 100 : 0) + "%";
      };
      window.addEventListener("scroll", track, { passive: true });
      window.addEventListener("resize", track);
      track();
    }

    var body = document.getElementById("chapter-body");
    var tip = document.getElementById("tip");
    if (!body || !tip) return;

    var dict = window.CHAPTER_DICT || {}, active = null;

    function place(el) {
      var r = el.getBoundingClientRect();
      tip.style.display = "block";
      var w = tip.offsetWidth, h = tip.offsetHeight;
      var left = r.left + window.scrollX;
      if (left + w > window.innerWidth - 12) left = window.innerWidth - w - 12;
      if (left < 12) left = 12;
      var top = r.bottom + window.scrollY + 8;
      if (r.bottom + h + 20 > window.innerHeight) {
        var above = r.top + window.scrollY - h - 8;
        if (above > window.scrollY) top = above;
      }
      tip.style.left = left + "px";
      tip.style.top = top + "px";
    }

    function hide() {
      tip.style.display = "none";
      if (active) { active.classList.remove("active"); active = null; }
    }

    body.addEventListener("click", function (e) {
      var el = e.target.closest("w");
      if (!el) return;
      e.stopPropagation();
      if (active === el) { hide(); return; }
      if (active) active.classList.remove("active");
      active = el;
      el.classList.add("active");

      var info = dict[el.dataset.k];
      var html = '<div class="tip-word">' + el.textContent + "</div>";
      if (!info) {
        html += '<div class="tip-none">لا توجد ترجمة لهذه الكلمة</div>';
      } else {
        if (info.p) html += '<div class="tip-pos">' + info.p + "</div>";
        if (info.t) html += '<div class="tip-tr">' + info.t + "</div>";
        if (info.d) html += '<div class="tip-def">' + info.d + "</div>";
        if (!info.v) html += '<div class="tip-flag">مدخل غير مراجَع</div>';
      }
      tip.innerHTML = html;
      place(el);
    });

    document.addEventListener("click", hide);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape") hide(); });
    window.addEventListener("resize", hide);
  });
})();
