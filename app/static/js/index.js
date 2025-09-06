(function () {
    const dataEl = document.getElementById("page-data");
    let pageData = { maxMap: {}, subjectMap: {} };
    if (dataEl && dataEl.textContent) {
        try {
            pageData = JSON.parse(dataEl.textContent) || pageData;
        } catch (_) {}
    }
    // Fallback: if page-data is missing, build maps from DOM
    let { maxMap = {}, subjectMap = {} } = pageData;
    if (
        !maxMap ||
        Object.keys(maxMap).length === 0 ||
        !subjectMap ||
        Object.keys(subjectMap).length === 0
    ) {
        try {
            const seriesSelectEl = document.getElementById("series");
            if (seriesSelectEl) {
                const groups = Array.from(seriesSelectEl.querySelectorAll("optgroup"));
                const tmpMax = {};
                const tmpSubj = {};
                groups.forEach((g) => {
                    const subj = g.getAttribute("label") || "その他";
                    Array.from(g.querySelectorAll("option")).forEach((opt) => {
                        const id = opt.value;
                        const mx = Number(opt.getAttribute("data-max-index")) || NaN;
                        if (Number.isFinite(mx)) tmpMax[id] = mx;
                        tmpSubj[id] = subj;
                    });
                });
                if (Object.keys(tmpMax).length) maxMap = tmpMax;
                if (Object.keys(tmpSubj).length) subjectMap = tmpSubj;
            }
        } catch (_) {}
    }

    const form = document.getElementById("quizForm");
    const createBtn = document.getElementById("createBtn");
    const createBtnLabel = document.getElementById("createBtnLabel");
    const section = document.getElementById("previewSection");
    const dialog = section ? section.querySelector(".preview-dialog") : null;
    const startEl = document.getElementById("start");
    const endEl = document.getElementById("end");
    const countEl = document.getElementById("count");
    const countField = document.getElementById("countField");
    const directionFieldset = document.querySelector(".direction-radios");
    const modeQuizBtn = document.getElementById("modeQuiz");
    const modePracticeBtn = document.getElementById("modePractice");
    const heroTitle = document.getElementById("heroTitle");
    const modeDesc = document.getElementById("modeDesc");
    let currentMode = "quiz";

    const UA = navigator.userAgent || "";
    const IS_MOBILE = /Mobi|Android|iPhone|iPad|iPod/i.test(UA);
    const IS_IOS = /iP(hone|ad|od)/i.test(UA) || (UA.includes("Mac") && "ontouchend" in document);

    const frameQuiz = document.getElementById("pdfFrameQuiz");
    const seriesSelect = document.getElementById("series");
    const seriesCustomRoot = document.getElementById("seriesSelectCustom");
    const seriesHidden = document.getElementById("seriesHidden");
    const subjectRadios = document.querySelectorAll('input[name="subject"]');
    const maxSpan = document.getElementById("maxSpan");
    const maxSpan2 = document.getElementById("maxSpan2");
    const maxHelp = document.getElementById("maxHelp");
    const maxHelp2 = document.getElementById("maxHelp2");

    // Preview settings panel elements
    const psSeries = document.getElementById("ps-series");
    const psRange = document.getElementById("ps-range");
    const psCount = document.getElementById("ps-count");
    const psDirection = document.getElementById("ps-direction");

    const saveBtn = document.getElementById("saveBtn");
    const printBtn = document.getElementById("printBtn");
    const downloadLinkQuiz = document.getElementById("downloadLinkQuiz");
    const openLinkQuiz = document.getElementById("openLinkQuiz");
    const filenameQuizEl = document.getElementById("pdfFilenameQuiz");

    let urlQuiz = null;
    let blobQuiz = null;

    function openPreviewOverlay() {
        if (!section) return;
        section.classList.remove("hidden");
        section.setAttribute("aria-hidden", "false");
        document.body.classList.add("no-scroll");
        const focusTarget = document.getElementById("saveBtn") || dialog;
        if (focusTarget) {
            try {
                focusTarget.focus({ preventScroll: true });
            } catch (_) {}
        }
        document.addEventListener("keydown", onOverlayKeydown);
    }
    function closePreviewOverlay() {
        if (!section) return;
        section.classList.add("hidden");
        section.setAttribute("aria-hidden", "true");
        document.body.classList.remove("no-scroll");
        document.removeEventListener("keydown", onOverlayKeydown);
    }
    function onOverlayKeydown(e) {
        if (e.key === "Escape") {
            e.preventDefault();
            closePreviewOverlay();
            return;
        }
        const key = (e.key || "").toLowerCase();
        if ((e.metaKey || e.ctrlKey) && key === "p") {
            e.preventDefault();
            e.stopPropagation();
            handlePrint();
        }
    }
    // Close when clicking outside the dialog
    if (section && dialog) {
        section.addEventListener("click", (e) => {
            if (!dialog.contains(e.target)) closePreviewOverlay();
        });
    }

    function toNumber(val) {
        const n = Number(val);
        return Number.isFinite(n) ? n : NaN;
    }
    function currentSeries() {
        return seriesSelect ? seriesSelect.value : "1900";
    }
    function currentSubject() {
        const r = document.querySelector('input[name="subject"]:checked');
        return r ? r.value : "その他";
    }
    function subjectForCurrentSeries() {
        const s = currentSeries();
        const subj = subjectMap[s];
        return subj || currentSubject();
    }
    function applyMaxBySeries() {
        const s = currentSeries();
        const mx = maxMap[s] || 1900;
        startEl.max = String(mx);
        endEl.max = String(mx);
        if (maxSpan) maxSpan.textContent = String(mx);
        if (maxSpan2) maxSpan2.textContent = String(mx);
        if (maxHelp) maxHelp.textContent = String(mx);
        if (maxHelp2) maxHelp2.textContent = String(mx);
        if (Number(startEl.value) > mx) startEl.value = String(mx);
        if (Number(endEl.value) > mx) endEl.value = String(mx);
    }
    function applyDirectionLabels() {
        const subj = subjectForCurrentSeries();
        const ja = document.getElementById("directionLabelJA");
        const en = document.getElementById("directionLabelEN");
        if (!ja || !en) return;
        if (subj === "古文") {
            ja.textContent = "古→現";
            en.textContent = "現→古";
        } else {
            ja.textContent = "英→日";
            en.textContent = "日→英";
        }
    }

    function seriesLabel(value) {
        try {
            if (!seriesSelect) return value;
            const opt = seriesSelect.querySelector(`option[value="${CSS.escape(value)}"]`);
            return opt ? opt.textContent : value;
        } catch (_) {
            return value;
        }
    }

    function directionLabel() {
        const r = document.querySelector('input[name="direction"]:checked');
        const val = r ? r.value : "ja";
        const subj = subjectForCurrentSeries();
        if (subj === "古文") {
            if (val === "ja") return "古→現";
            if (val === "en") return "現→古";
            return "混合";
        }
        if (val === "ja") return "英→日";
        if (val === "en") return "日→英";
        return "混合";
    }

    function updatePreviewSettingsPanel() {
        if (psSeries) psSeries.textContent = seriesLabel(currentSeries());
        if (psRange) psRange.textContent = `${startEl.value} 〜 ${endEl.value}`;
        if (psCount) psCount.textContent = countEl.value;
        if (psDirection) psDirection.textContent = directionLabel();
        // quiz/practice で表示切替
        const onlyQuiz = document.querySelectorAll('.settings-row[data-only="quiz"]');
        onlyQuiz.forEach((el) => {
            el.style.display = currentMode === "practice" ? "none" : "grid";
        });
    }
    function updateButtonState() {
        endEl.setCustomValidity("");
        countEl.setCustomValidity("");
        const s = toNumber(startEl.value);
        const e = toNumber(endEl.value);
        const c = toNumber(countEl.value);
        let valid = startEl.checkValidity() && endEl.checkValidity();
        if (currentMode === "quiz") valid = valid && countEl.checkValidity();
        if (valid && !Number.isNaN(s) && !Number.isNaN(e)) {
            if (e < s) {
                endEl.setCustomValidity("終了番号は開始番号以上にしてください");
                valid = false;
            }
        }
        if (currentMode === "quiz") {
            if (valid && !Number.isNaN(s) && !Number.isNaN(e) && !Number.isNaN(c)) {
                const available = Math.max(0, e - s + 1);
                if (c < 1) {
                    countEl.setCustomValidity("問題数は1以上を指定してください");
                    valid = false;
                } else if (available > 0 && c > available) {
                    countEl.setCustomValidity(
                        `問題数は範囲内の単語数（最大 ${available}）以下にしてください`,
                    );
                    valid = false;
                }
            }
            if (!countEl.checkValidity()) valid = false;
        }
        if (!endEl.checkValidity()) valid = false;
        createBtn.disabled = !valid;
        createBtn.setAttribute("aria-disabled", String(!valid));
        createBtn.style.opacity = !valid ? 0.7 : 1;
        createBtn.style.pointerEvents = !valid ? "none" : "auto";
    }
    function setLoading(loading) {
        createBtn.disabled = loading;
        createBtn.style.opacity = loading ? 0.7 : 1;
        createBtn.style.pointerEvents = loading ? "none" : "auto";
        createBtn.classList.toggle("is-loading", loading);
        const label = "PDF を作成";
        createBtn.innerHTML = loading
            ? '<span class="btn-icon" aria-hidden="true"><svg class="spin"><use href="#i-spinner"/></svg></span><span>生成中…</span>'
            : '<span class="btn-icon" aria-hidden="true"><svg><use href="#i-file"/></svg></span><span>' +
              label +
              "</span>";
        const main = document.getElementById("main");
        if (main) main.setAttribute("aria-busy", loading ? "true" : "false");
    }
    function applyMode(mode) {
        currentMode = mode === "practice" ? "practice" : "quiz";
        if (modeQuizBtn && modePracticeBtn) {
            if (currentMode === "quiz") {
                modeQuizBtn.classList.add("is-active");
                modeQuizBtn.setAttribute("aria-selected", "true");
                modePracticeBtn.classList.remove("is-active");
                modePracticeBtn.setAttribute("aria-selected", "false");
            } else {
                modePracticeBtn.classList.add("is-active");
                modePracticeBtn.setAttribute("aria-selected", "true");
                modeQuizBtn.classList.remove("is-active");
                modeQuizBtn.setAttribute("aria-selected", "false");
            }
        }
        if (heroTitle)
            heroTitle.textContent =
                currentMode === "practice" ? "学習用PDFを作成" : "単語テストを作成";
        if (modeDesc)
            modeDesc.textContent =
                currentMode === "practice"
                    ? "単語帳と範囲を選ぶと、その範囲の全単語で書き取り練習用PDFを作成します（1ページ20行）。"
                    : "単語帳を選んで範囲・形式を指定してください。";
        if (countField) countField.style.display = currentMode === "practice" ? "none" : "";
        if (countEl) countEl.required = currentMode !== "practice";
        if (directionFieldset) {
            const hide = currentMode === "practice";
            directionFieldset.style.display = hide ? "none" : "";
            directionFieldset.setAttribute("aria-hidden", hide ? "true" : "false");
        }
        if (createBtnLabel) createBtnLabel.textContent = "PDF を作成";
        updateButtonState();
        updatePreviewSettingsPanel();
    }

    function buildCustomSelect() {
        if (!seriesSelect || !seriesCustomRoot) return;
        try {
            const trigger = document.createElement("button");
            trigger.type = "button";
            trigger.className = "select-trigger";
            trigger.setAttribute("aria-haspopup", "listbox");
            trigger.setAttribute("aria-expanded", "false");
            const labelText = () => {
                const opt = seriesSelect.options[seriesSelect.selectedIndex];
                return opt ? opt.textContent : "";
            };
            trigger.innerHTML =
                '<span class="select-leading"><svg width="18" height="18"><use href="#i-book"/></svg></span><span class="select-label"></span><span class="select-caret" aria-hidden="true"><svg width="18" height="18"><use href="#i-chevron-down"/></svg></span>';
            trigger.querySelector(".select-label").textContent = labelText();
            const searchWrap = document.createElement("div");
            searchWrap.className = "select-search";
            const searchInput = document.createElement("input");
            searchInput.type = "text";
            searchInput.placeholder = "検索…";
            searchInput.setAttribute("aria-label", "単語帳を検索");
            searchWrap.appendChild(searchInput);
            const list = document.createElement("ul");
            list.className = "select-list";
            list.role = "listbox";
            list.tabIndex = -1;
            const buildFromSelect = () => {
                const subjectFilter = currentSubject();
                const children = Array.from(seriesSelect.children);
                children.forEach((node) => {
                    if (node.tagName === "OPTGROUP") {
                        const groupLabel = node.getAttribute("label") || "";
                        if (groupLabel !== subjectFilter) return;
                        Array.from(node.children).forEach((opt) => {
                            const li = document.createElement("li");
                            li.className = "select-option";
                            li.role = "option";
                            li.dataset.value = opt.value;
                            li.textContent = opt.textContent;
                            if (opt.selected) li.setAttribute("aria-selected", "true");
                            li.addEventListener("click", () => {
                                selectValue(opt.value);
                                closeList();
                                trigger.focus();
                            });
                            list.appendChild(li);
                        });
                    }
                });
            };
            buildFromSelect();
            const applySearch = () => {
                const q = (searchInput.value || "").toLowerCase().trim();
                const items = Array.from(list.querySelectorAll(".select-option"));
                items.forEach((el) => {
                    const match = el.textContent.toLowerCase().includes(q);
                    el.style.display = match ? "" : "none";
                });
            };
            searchInput.addEventListener("input", applySearch);
            function openList() {
                const card = seriesCustomRoot.closest(".card");
                if (card) card.classList.add("raise");
                seriesCustomRoot.classList.add("open");
                seriesCustomRoot.hidden = false;
                trigger.setAttribute("aria-expanded", "true");
                searchInput.focus();
            }
            function closeList() {
                const card = seriesCustomRoot.closest(".card");
                if (card) card.classList.remove("raise");
                seriesCustomRoot.classList.remove("open");
                trigger.setAttribute("aria-expanded", "false");
            }
            function toggleList() {
                if (seriesCustomRoot.classList.contains("open")) closeList();
                else openList();
            }
            function selectValue(value) {
                if (seriesSelect.value === value) return;
                seriesSelect.value = value;
                list.querySelectorAll('.select-option[aria-selected="true"]').forEach((el) =>
                    el.removeAttribute("aria-selected"),
                );
                const el = list.querySelector(`.select-option[data-value="${CSS.escape(value)}"]`);
                if (el) el.setAttribute("aria-selected", "true");
                trigger.querySelector(".select-label").textContent = labelText();
                seriesSelect.dispatchEvent(new Event("change", { bubbles: true }));
            }
            trigger.addEventListener("click", toggleList);
            trigger.addEventListener("keydown", (e) => {
                if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    openList();
                }
            });
            list.addEventListener("keydown", (e) => {
                const options = Array.from(list.querySelectorAll(".select-option"));
                const current = options.findIndex(
                    (o) => o.getAttribute("aria-selected") === "true",
                );
                if (e.key === "ArrowDown") {
                    e.preventDefault();
                    const next = Math.min(options.length - 1, current + 1);
                    options[next].click();
                } else if (e.key === "ArrowUp") {
                    e.preventDefault();
                    const prev = Math.max(0, current - 1);
                    options[prev].click();
                } else if (e.key === "Escape") {
                    e.preventDefault();
                    closeList();
                    trigger.focus();
                } else if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    closeList();
                    trigger.focus();
                }
            });
            if (seriesCustomRoot.dataset.bound !== "1") {
                document.addEventListener("click", (e) => {
                    if (!seriesCustomRoot.contains(e.target)) closeList();
                });
                seriesCustomRoot.dataset.bound = "1";
            }
            seriesCustomRoot.innerHTML = "";
            seriesCustomRoot.appendChild(trigger);
            seriesCustomRoot.appendChild(searchWrap);
            seriesCustomRoot.appendChild(list);
            seriesCustomRoot.hidden = false;
            seriesSelect.classList.add("sr-only-select");
        } catch (_) {}
    }

    function selectFirstInSubject() {
        if (!seriesSelect) return;
        const subj = currentSubject();
        const groups = Array.from(seriesSelect.querySelectorAll("optgroup"));
        const grp = groups.find((g) => (g.getAttribute("label") || "") === subj);
        let target = null;
        if (grp && subj === "英語") {
            target = grp.querySelector('option[value="1900"]') || null;
        }
        if (!target) {
            target = grp ? grp.querySelector("option") : null;
        }
        if (!target) target = seriesSelect.querySelector("option");
        if (target) {
            if (seriesSelect.value !== target.value) {
                seriesSelect.value = target.value;
                seriesSelect.dispatchEvent(new Event("change", { bubbles: true }));
            } else {
                applyMaxBySeries();
                updateButtonState();
            }
        }
    }

    async function fetchCombined(fd) {
        const url = currentMode === "practice" ? `${form.action}?type=practice` : `${form.action}`;
        const res = await fetch(url, { method: "POST", body: fd });
        if (!res.ok) {
            const text = await res.text();
            throw new Error("PDF 生成に失敗しました\n" + text);
        }
        const cd = res.headers.get("Content-Disposition") || "";
        const match = /filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i.exec(cd);
        let filename = "quiz_answers.pdf";
        if (match) filename = decodeURIComponent(match[1] || match[2] || filename);
        const blob = await res.blob();
        const blobUrl = URL.createObjectURL(blob);
        return { blob, blobUrl, filename };
    }

    async function handleSubmit(ev) {
        ev.preventDefault();
        updateButtonState();
        if (createBtn.disabled) {
            form.reportValidity();
            return;
        }
        setLoading(true);
        try {
            const fd = new FormData(form);
            const combined = await fetchCombined(fd);
            if (urlQuiz) URL.revokeObjectURL(urlQuiz);
            urlQuiz = combined.blobUrl;
            blobQuiz = combined.blob;
            if (IS_MOBILE || IS_IOS) {
                const w = window.open(urlQuiz, "_blank");
                if (!w && openLinkQuiz) {
                    openLinkQuiz.href = urlQuiz;
                    openLinkQuiz.click();
                }
                closePreviewOverlay();
            } else {
                frameQuiz.src = urlQuiz;
                openPreviewOverlay();
            }
            downloadLinkQuiz.href = urlQuiz;
            downloadLinkQuiz.download = combined.filename;
            openLinkQuiz.href = urlQuiz;
            filenameQuizEl.value = combined.filename;
        } catch (e) {
            alert(e.message || e);
        } finally {
            setLoading(false);
        }
    }

    function handleSave() {
        downloadLinkQuiz.click();
    }
    function handlePrint() {
        try {
            if (!urlQuiz) return;
            const ua = navigator.userAgent || "";
            const isMobile = /Mobi|Android|iPhone|iPad|iPod/i.test(ua);
            const isIOS =
                /iP(hone|ad|od)/i.test(ua) || (ua.includes("Mac") && "ontouchend" in document);
            if (isMobile || isIOS) {
                const win = window.open(urlQuiz, "_blank");
                const tryShare = async () => {
                    try {
                        const filename = (filenameQuizEl && filenameQuizEl.value) || "quiz.pdf";
                        if (blobQuiz && "share" in navigator) {
                            const file = new File([blobQuiz], filename, {
                                type: "application/pdf",
                            });
                            if (navigator.canShare && navigator.canShare({ files: [file] })) {
                                await navigator.share({
                                    files: [file],
                                    title: "PDF",
                                    text: "PDF を共有・印刷",
                                });
                                return true;
                            } else {
                                await navigator.share({
                                    title: "PDF",
                                    text: "PDF を共有・印刷",
                                    url: urlQuiz,
                                });
                                return true;
                            }
                        }
                    } catch (_) {}
                    return false;
                };
                tryShare().then((shared) => {
                    if (shared) return;
                    if (win) {
                        let attempts = 0;
                        const maxAttempts = 5;
                        const timer = setInterval(() => {
                            attempts += 1;
                            try {
                                win.focus();
                                win.print();
                                clearInterval(timer);
                            } catch (_) {}
                            if (attempts >= maxAttempts) {
                                clearInterval(timer);
                            }
                        }, 700);
                    } else if (openLinkQuiz) {
                        openLinkQuiz.href = urlQuiz;
                        openLinkQuiz.click();
                    }
                });
                return;
            }
            if (frameQuiz && frameQuiz.contentWindow) {
                frameQuiz.contentWindow.focus();
                frameQuiz.contentWindow.print();
            }
        } catch (_) {}
    }

    document.getElementById("panel-quiz").hidden = false;
    const answersPanel = document.getElementById("panel-answers");
    if (answersPanel) answersPanel.hidden = true;

    if (form) form.addEventListener("submit", handleSubmit);
    if (modeQuizBtn) modeQuizBtn.addEventListener("click", () => applyMode("quiz"));
    if (modePracticeBtn) modePracticeBtn.addEventListener("click", () => applyMode("practice"));
    if (IS_MOBILE || IS_IOS) {
        if (saveBtn) saveBtn.style.display = "none";
        if (printBtn) printBtn.style.display = "none";
    } else {
        if (saveBtn) saveBtn.addEventListener("click", handleSave);
        if (printBtn) printBtn.addEventListener("click", handlePrint);
    }
    const onInputChange = () => {
        updateButtonState();
        updatePreviewSettingsPanel();
    };
    startEl.addEventListener("input", onInputChange);
    endEl.addEventListener("input", onInputChange);
    countEl.addEventListener("input", onInputChange);
    document
        .querySelectorAll('input[name="direction"]')
        .forEach((r) => r.addEventListener("change", updatePreviewSettingsPanel));
    if (seriesSelect) {
        buildCustomSelect();
        seriesSelect.addEventListener("change", () => {
            if (seriesHidden) seriesHidden.value = currentSeries();
            applyMaxBySeries();
            applyDirectionLabels();
            updateButtonState();
            updatePreviewSettingsPanel();
        });
    }
    if (subjectRadios && subjectRadios.length) {
        subjectRadios.forEach((r) =>
            r.addEventListener("change", () => {
                selectFirstInSubject();
                buildCustomSelect();
                applyDirectionLabels();
                updatePreviewSettingsPanel();
            }),
        );
    }
    try {
        if (seriesSelect && currentSubject() === "英語" && currentSeries() !== "1900") {
            const grp = Array.from(seriesSelect.querySelectorAll("optgroup")).find(
                (g) => (g.getAttribute("label") || "") === "英語",
            );
            const opt1900 = grp ? grp.querySelector('option[value="1900"]') : null;
            if (opt1900) {
                seriesSelect.value = "1900";
                seriesSelect.dispatchEvent(new Event("change", { bubbles: true }));
                buildCustomSelect();
            }
        }
    } catch (_) {}
    if (seriesHidden) seriesHidden.value = currentSeries();
    applyMaxBySeries();
    applyDirectionLabels();
    updateButtonState();
    applyMode("quiz");
    updatePreviewSettingsPanel();

    window.addEventListener("beforeunload", () => {
        if (urlQuiz) URL.revokeObjectURL(urlQuiz);
    });
})();
