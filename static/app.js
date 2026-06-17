// imgchecker 前端逻辑

const API = {
    scan(path, phash, ssim, ssimEnabled) {
        return fetch(`${BASE_PATH}/api/scan`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path, phash_threshold: phash, ssim_threshold: ssim, ssim_enabled: ssimEnabled })
        }).then(r => { if (!r.ok) return r.json().then(e => Promise.reject(e)); return r.json(); });
    },
    browse(path) {
        return fetch(`${BASE_PATH}/api/browse`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path })
        }).then(r => { if (!r.ok) return r.json().then(e => Promise.reject(e)); return r.json(); });
    },
    cancel() {
        return fetch(`${BASE_PATH}/api/scan/cancel`, { method: 'POST' }).then(r => r.json());
    },
    progress() {
        return fetch(`${BASE_PATH}/api/scan/progress`).then(r => r.json());
    },
    results() {
        return fetch(`${BASE_PATH}/api/results`).then(r => r.json());
    },
    delete(paths) {
        return fetch(`${BASE_PATH}/api/delete`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ paths })
        }).then(r => r.json());
    },
    loadCache(dirPath) {
        return fetch(`${BASE_PATH}/api/cache/load`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ dir_path: dirPath })
        }).then(r => { if (!r.ok) return r.json().then(e => Promise.reject(e)); return r.json(); });
    },
    _encodePath(path) {
        return btoa(unescape(encodeURIComponent(path))).replace(/[+/=]/g, c => ({'+':'-','/':'_','=':''}[c] || c));
    },
    thumbnail(path, w, h) {
        const encoded = API._encodePath(path);
        return `${BASE_PATH}/api/thumbnail-b64?path=${encoded}&width=${w}&height=${h}`;
    },
    image(path) {
        const encoded = API._encodePath(path);
        return `${BASE_PATH}/api/image-b64?path=${encoded}`;
    },
};

const BASE_PATH = (function() {
    const path = window.location.pathname;
    const dir = path.replace(/\/index\.html$/, '');
    return dir.replace(/\/$/, '') || '';
})();

class App {
    constructor() {
        this.state = {
            scanning: false,
            results: [],
            selected: new Set(),
            currentView: 'idle',
            preview: { groupId: null, index: 0, images: [] }
        };
        this._zoom = { scale: 1, x: 0, y: 0 };
        this.confirmCallback = null;
        this.initElements();
        this.bindEvents();
        this.initZoomPan();
        this.handleResize();
        this.loadConfig();
        this.loadCacheList();
        this.showView('idle');
    }

    initElements() {
        this.e = {
            scanPath:          document.getElementById('scanPath'),
            btnBrowse:         document.getElementById('btnBrowse'),
            phashSlider:       document.getElementById('phashThreshold'),
            phashValue:        document.getElementById('phashValue'),
            ssimSlider:        document.getElementById('ssimThreshold'),
            ssimValue:         document.getElementById('ssimValue'),
            ssimEnabled:       document.getElementById('ssimEnabled'),
            btnScan:           document.getElementById('btnScan'),
            btnCancel:         document.getElementById('btnCancel'),
            btnBackConfig:     document.getElementById('btnBackConfig'),
            sidebar:           document.getElementById('sidebar'),
            statsPanel:        document.getElementById('statsPanel'),
            statGroups:        document.getElementById('statGroups'),
            statImages:        document.getElementById('statImages'),
            statSelected:      document.getElementById('statSelected'),
            btnDeleteSelected: document.getElementById('btnDeleteSelected'),
            deleteCount:       document.getElementById('deleteCount'),
            resultsToolbar:    document.getElementById('resultsToolbar'),
            previewPrev:       document.querySelector('.preview-prev'),
            previewNext:       document.querySelector('.preview-next'),
            previewIndex:      document.querySelector('.preview-index'),
            statusView:        document.getElementById('statusView'),
            viewIdle:          document.getElementById('viewIdle'),
            viewScanning:      document.getElementById('viewScanning'),
            viewNoDupes:       document.getElementById('viewNoDupes'),
            mainStage:         document.getElementById('mainStage'),
            mainProgressFill:  document.getElementById('mainProgressFill'),
            mainProgressPercent: document.getElementById('mainProgressPercent'),
            mainProgressMsg:   document.getElementById('mainProgressMsg'),
            resultsContainer:  document.getElementById('resultsContainer'),
            confirmModal:      document.getElementById('confirmModal'),
            confirmMsg:        document.getElementById('confirmMsg'),
            btnConfirmCancel:  document.getElementById('btnConfirmCancel'),
            btnConfirmOk:      document.getElementById('btnConfirmOk'),
            imagePreviewModal: document.getElementById('imagePreviewModal'),
            previewImage:      document.querySelector('#imagePreviewModal .preview-image'),
            previewFilename:   document.querySelector('#imagePreviewModal .preview-filename'),
            previewSize:       document.querySelector('#imagePreviewModal .preview-size'),
            btnPreviewClose:   document.querySelector('#imagePreviewModal .preview-close'),
            toastContainer:    document.getElementById('toastContainer'),
            cacheHeader:       document.getElementById('cacheHeader'),
            cacheToggle:       document.getElementById('cacheToggle'),
            cacheBody:         document.getElementById('cacheBody'),
            cacheList:         document.getElementById('cacheList'),
            btnClearAllCache:  document.getElementById('btnClearAllCache'),
            btnRefreshCache:   document.getElementById('btnRefreshCache'),
            fileBrowserModal:  document.getElementById('fileBrowserModal'),
            btnBrowserBack:    document.getElementById('btnBrowserBack'),
            currentPath:       document.getElementById('currentPath'),
            fileList:          document.getElementById('fileList'),
            fileEmpty:         document.getElementById('fileEmpty'),
            btnBrowserCancel:  document.getElementById('btnBrowserCancel'),
            btnBrowserSelect:  document.getElementById('btnBrowserSelect')
        };
    }

    bindEvents() {
        this.e.btnBrowse.onclick   = () => this.pickFolder();
        this.e.btnScan.onclick     = () => this.startScan();
        this.e.btnCancel.onclick   = () => this.cancelScan();
        this.e.btnBackConfig.onclick = () => this.showConfigView();
        this.e.btnDeleteSelected.onclick = () => this.confirmDeleteSelected();
        this.e.btnConfirmCancel.onclick  = () => this.hideConfirm();
        this.e.btnConfirmOk.onclick     = () => { if (this.confirmCallback) this.confirmCallback(); };
        this.e.confirmModal.querySelector('.modal-overlay').onclick = () => this.hideConfirm();
        this.e.btnPreviewClose.onclick = () => this.hidePreview();
        this.e.imagePreviewModal.querySelector('.modal-overlay').onclick = () => this.hidePreview();
        this.e.previewPrev.onclick = () => this.navigatePreview(-1);
        this.e.previewNext.onclick = () => this.navigatePreview(1);
        this.e.cacheHeader.onclick = () => this.toggleCachePanel();
        this.e.btnClearAllCache.onclick = () => this.clearAllCache();
        this.e.btnRefreshCache.onclick = () => this.loadCacheList();
        this.e.btnBrowserBack.onclick = () => this.browseUp();
        this.e.btnBrowserCancel.onclick = () => this.hideFileBrowser();
        this.e.btnBrowserSelect.onclick = () => this.selectDirectory();
        this.e.fileBrowserModal.querySelector('.modal-overlay').onclick = () => this.hideFileBrowser();
        this.e.phashSlider.oninput = (ev) => { this.e.phashValue.textContent = ev.target.value; };
        this.e.ssimSlider.oninput  = (ev) => { this.e.ssimValue.textContent = (ev.target.value / 100).toFixed(2); };
        document.addEventListener('keydown', (ev) => {
            if (ev.key === 'Escape') {
                this.hidePreview();
                this.hideConfirm();
                this.hideFileBrowser();
            }
            if (this.e.imagePreviewModal.classList.contains('active')) {
                if (ev.key === 'ArrowLeft') {
                    ev.preventDefault();
                    this.navigatePreview(-1);
                } else if (ev.key === 'ArrowRight') {
                    ev.preventDefault();
                    this.navigatePreview(1);
                }
            }
        });
        window.addEventListener('resize', () => this.handleResize());
    }

    isMobile() {
        return window.innerWidth <= 768;
    }

    handleResize() {
        if (!this.isMobile()) {
            this.e.sidebar.classList.remove('collapsed');
        } else if (this.state.currentView !== 'idle') {
            this.e.sidebar.classList.add('collapsed');
        }
    }

    collapseSidebar() {
        if (this.isMobile()) {
            this.e.sidebar.classList.add('collapsed');
        }
    }

    expandSidebar() {
        this.e.sidebar.classList.remove('collapsed');
    }

    showConfigView() {
        this.expandSidebar();
    }

    showView(view) {
        this.state.currentView = view;
        const views = ['viewIdle', 'viewScanning', 'viewNoDupes'];
        views.forEach(id => { this.e[id].hidden = true; });
        this.e.statusView.hidden = (view === 'results');
        this.e.resultsContainer.hidden = (view !== 'results');
        this.e.resultsToolbar.hidden = (view !== 'results');

        switch (view) {
            case 'idle':
                this.e.viewIdle.hidden = false;
                break;
            case 'scanning':
                this.e.viewScanning.hidden = false;
                break;
            case 'nodupes':
                this.e.viewNoDupes.hidden = false;
                break;
            case 'results':
                break;
        }

        if (this.isMobile()) {
            if (view === 'idle') {
                this.expandSidebar();
            } else {
                this.collapseSidebar();
            }
        }
    }

    async pickFolder() {
        // 使用服务器端文件浏览器
        let startPath = this.e.scanPath.value.trim();
        if (!startPath) {
            startPath = navigator.platform.startsWith('Win') ? 'C:\\' : '/';
        }
        this._browserSelectedPath = null;
        this._browserCurrentPath = null;
        this.e.btnBrowserSelect.disabled = true;
        await this.browseTo(startPath);
        this.e.fileBrowserModal.classList.add('active');
    }

    async browseTo(path) {
        this.e.fileList.innerHTML = '';
        this.e.fileEmpty.hidden = true;
        this.e.currentPath.textContent = path;
        this._browserCurrentPath = path;
        this._browserSelectedPath = null;
        this.e.btnBrowserSelect.disabled = true;

        try {
            const data = await API.browse(path);
            this.e.currentPath.textContent = data.path;
            this._browserCurrentPath = data.path;
            this.e.btnBrowserBack.disabled = !data.parent;

            if (data.entries.length === 0) {
                this.e.fileEmpty.hidden = false;
            } else {
                this.e.fileEmpty.hidden = true;
                this.e.fileList.innerHTML = data.entries.map(entry => `
                    <div class="file-item" data-path="${this.attrEscape(entry.path)}" data-name="${this.attrEscape(entry.name)}">
                        <span class="file-icon">📁</span>
                        <span class="file-name">${this.htmlEscape(entry.name)}</span>
                    </div>
                `).join('');

                this.e.fileList.querySelectorAll('.file-item').forEach(item => {
                    item.onclick = () => {
                        this.e.fileList.querySelectorAll('.file-item.selected').forEach(s => s.classList.remove('selected'));
                        item.classList.add('selected');
                        this._browserSelectedPath = item.dataset.path;
                        this.e.btnBrowserSelect.disabled = false;
                    };
                    item.ondblclick = () => {
                        this.browseTo(item.dataset.path);
                    };
                });
            }
        } catch (err) {
            this.e.fileEmpty.hidden = false;
            this.e.fileEmpty.textContent = err.detail || '无法访问该目录';
            this.e.btnBrowserBack.disabled = !this._browserCurrentPath;
        }
    }

    async browseUp() {
        const current = this._browserCurrentPath;
        if (!current) return;
        const parent = new URL('file:///' + current.replace(/\\/g, '/')).pathname.replace(/^\//, current.includes('\\') ? 'C:\\' : '/');
        // 简单取父目录
        const sep = current.includes('\\') ? '\\' : '/';
        const parts = current.replace(/[\\/]$/, '').split(sep);
        if (parts.length <= 1) return;
        parts.pop();
        const parentPath = parts.join(sep) || (sep === '\\' ? parts[0] + '\\' : '/');
        await this.browseTo(parentPath);
    }

    selectDirectory() {
        if (this._browserSelectedPath) {
            this.e.scanPath.value = this._browserSelectedPath;
            this.hideFileBrowser();
        }
    }

    hideFileBrowser() {
        this.e.fileBrowserModal.classList.remove('active');
    }

    async loadConfig() {
        try {
            const cfg = await fetch(`${BASE_PATH}/api/config`).then(r => r.json());
            this.e.phashSlider.value = cfg.phash_threshold ?? 10;
            this.e.ssimSlider.value = Math.round((cfg.ssim_threshold ?? 0.90) * 100);
            this.e.ssimEnabled.checked = cfg.ssim_enabled ?? true;
            this.e.phashValue.textContent = this.e.phashSlider.value;
            this.e.ssimValue.textContent = (this.e.ssimSlider.value / 100).toFixed(2);
        } catch {
            // 保持默认值
        }
    }

    async startScan() {
        const path = this.e.scanPath.value.trim();
        if (!path) { this.toast('请输入扫描路径', 'warning'); return; }

        this.setScanning(true);
        this.showView('scanning');
        this.updateMainProgress('scanning', 0, 0, '正在提交扫描任务...');

        try {
            const phash = parseInt(this.e.phashSlider.value, 10);
            const ssim = parseInt(this.e.ssimSlider.value, 10) / 100;
            const ssimEnabled = this.e.ssimEnabled.checked;
            await API.scan(path, phash, ssim, ssimEnabled);
            this.pollProgress();
        } catch (err) {
            this.setScanning(false);
            this.showView('idle');
            this.toast('启动扫描失败: ' + (err.detail || err.message), 'error');
        }
    }

    async cancelScan() {
        try {
            const res = await API.cancel();
            if (res.status === 'cancelled') {
                this.toast('正在取消扫描...', 'warning');
            }
        } catch (err) {
            this.toast('取消扫描失败', 'error');
        }
    }

    pollProgress() {
        const poll = async () => {
            try {
                const prog = await API.progress();
                this.updateMainProgress(prog.stage, prog.current, prog.total, prog.message);
                if (prog.stage === 'done') {
                    await this.loadResults();
                } else if (prog.stage === 'error' || prog.stage === 'idle') {
                    // idle 表示被取消
                    this.setScanning(false);
                    if (prog.message.includes('取消')) {
                        this.toast('扫描已取消', 'warning');
                    }
                    this.showView('idle');
                } else {
                    setTimeout(poll, 500);
                }
            } catch {
                setTimeout(poll, 1000);
            }
        };
        poll();
    }

    updateMainProgress(stage, current, total, message) {
        const labels = { scanning: '扫描中', hashing: '计算哈希', verifying: '验证相似度', done: '完成', error: '出错', idle: '就绪' };
        this.e.mainStage.textContent = labels[stage] || stage;
        const pct = total > 0 ? Math.round((current / total) * 100) : 0;
        this.e.mainProgressFill.style.width = pct + '%';
        this.e.mainProgressPercent.textContent = pct + '%';
        this.e.mainProgressMsg.textContent = message;
    }

    setScanning(active) {
        this.state.scanning = active;
        this.e.btnScan.disabled = active;
        this.e.btnCancel.disabled = !active;
        if (this.e.btnScan.querySelector) {
            this.e.btnScan.querySelector('.btn-text').hidden = active;
            this.e.btnScan.querySelector('.btn-loading').hidden = !active;
        }
    }

    async loadResults() {
        try {
            const data = await API.results();
            this.state.results = data;
            document.querySelector('.main-content').scrollTop = 0;
            this.renderResults();
            this.updateStats();
            this.setScanning(false);

            if (data.length > 0) {
                this.showView('results');
                this.toast(`发现 ${data.length} 组相似图片`, 'success');
            } else {
                this.showView('nodupes');
                this.toast('未发现相似图片', 'success');
            }
            this.loadCacheList();
        } catch (err) {
            this.toast('加载结果失败', 'error');
            this.setScanning(false);
            this.showView('idle');
        }
    }

    updateStats() {
        const totalImages   = this.state.results.reduce((s, g) => s + g.images.length, 0);
        const totalSelected = this.state.selected.size;
        this.e.statGroups.textContent   = this.state.results.length;
        this.e.statImages.textContent   = totalImages;
        this.e.statSelected.textContent = totalSelected;
        this.e.btnDeleteSelected.hidden = totalSelected === 0;
        this.e.deleteCount.textContent  = totalSelected;
        this.e.statsPanel.hidden = this.state.results.length === 0;
        if (this.state.results.length > 0 && this.e.resultsToolbar) {
            this.e.resultsToolbar.hidden = false;
        }
    }

    renderResults() {
        const { results, selected } = this.state;
        if (!results.length) return;

        this.e.resultsContainer.innerHTML = results.map(grp => {
            const imagesHtml = grp.images.map((img) => {
                const isSel  = selected.has(img.path);
                const name   = img.filename.length > 24 ? img.filename.slice(0, 22) + '…' : img.filename;
                const pathId = this.pathToId(img.path);
                return `
                <div class="image-card ${isSel ? 'selected' : ''}" data-path-id="${pathId}" data-raw-path="${this.attrEscape(img.path)}">
                    <div class="card-check">${isSel ? '✓' : ''}</div>
                    <img class="card-thumb" data-src="${API.thumbnail(img.path, 300, 300)}" alt="${this.attrEscape(img.filename)}" loading="lazy">
                    <div class="card-info">
                        <div class="card-filename" title="${this.attrEscape(img.filename)}">${this.htmlEscape(name)}</div>
                        <div class="card-meta">
                            <span>${img.size_mb.toFixed(2)} MB</span>
                            <span>${img.width}×${img.height}</span>
                        </div>
                        <div class="card-path" title="${this.attrEscape(img.path)}">${this.htmlEscape(img.path)}</div>
                    </div>
                </div>`;
            }).join('');

            return `
            <div class="group-card" data-group-id="${grp.group_id}">
                <div class="group-header">
                    <div class="group-title">
                        <span class="group-badge">#${grp.group_id}</span>
                        <span class="group-count">${grp.images.length} 张相似图片</span>
                    </div>
                    <div class="group-actions">
                        <button class="btn-select-all" data-action="select-all" data-group="${grp.group_id}">全选</button>
                        <button class="btn-select-none" data-action="select-none" data-group="${grp.group_id}">取消全选</button>
                    </div>
                </div>
                <div class="image-grid">${imagesHtml}</div>
            </div>`;
        }).join('');

        this.e.resultsContainer.querySelectorAll('.image-card').forEach(card => {
            card.onclick = () => this.toggleCard(card);
            card.ondblclick = (e) => {
                e.preventDefault();
                const path = card.dataset.rawPath;
                const filename = card.querySelector('.card-filename').title;
                const meta = card.querySelector('.card-meta');
                const sizeStr = meta ? meta.textContent : '';
                const groupId = parseInt(card.closest('.group-card').dataset.groupId, 10);
                const group = this.state.results.find(g => g.group_id === groupId);
                const index = group ? group.images.findIndex(img => img.path === path) : 0;
                this.showPreview(groupId, index, filename, sizeStr, path);
            };
        });

        this.e.resultsContainer.querySelectorAll('[data-action]').forEach(btn => {
            btn.onclick = () => this.handleGroupAction(btn.dataset.action, parseInt(btn.dataset.group, 10));
        });

        this.lazyLoadThumbnails();
    }

    toggleCard(card) {
        const path = card.dataset.rawPath;
        if (this.state.selected.has(path)) {
            this.state.selected.delete(path);
            card.classList.remove('selected');
            card.querySelector('.card-check').textContent = '';
        } else {
            this.state.selected.add(path);
            card.classList.add('selected');
            card.querySelector('.card-check').textContent = '✓';
        }
        this.updateStats();
    }

    handleGroupAction(action, groupId) {
        const grp = this.state.results.find(g => g.group_id === groupId);
        if (!grp) return;

        if (action === 'select-all') {
            grp.images.forEach(img => this.state.selected.add(img.path));
        } else if (action === 'select-none') {
            grp.images.forEach(img => this.state.selected.delete(img.path));
        }

        this.e.resultsContainer.querySelectorAll(`.group-card[data-group-id="${groupId}"] .image-card`).forEach(card => {
            const isSel = this.state.selected.has(card.dataset.rawPath);
            card.classList.toggle('selected', isSel);
            card.querySelector('.card-check').textContent = isSel ? '✓' : '';
        });

        this.updateStats();
    }

    lazyLoadThumbnails() {
        const observer = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    const img = entry.target;
                    if (img.dataset.src) {
                        img.src = img.dataset.src;
                        img.removeAttribute('data-src');
                        img.onerror = () => {
                            img.style.display = 'none';
                            const placeholder = document.createElement('div');
                            placeholder.className = 'card-thumb-placeholder';
                            placeholder.textContent = '⚠️';
                            img.parentNode.insertBefore(placeholder, img);
                        };
                    }
                    observer.unobserve(img);
                }
            });
        }, { rootMargin: '200px' });

        this.e.resultsContainer.querySelectorAll('img[data-src]').forEach(img => observer.observe(img));
    }

    confirmDeleteSelected() {
        const paths = Array.from(this.state.selected);
        if (!paths.length) return;
        this.showConfirm(`确认删除选中的 ${paths.length} 张图片吗？此操作无法撤销。`, () => {
            this.hideConfirm();
            this.executeDelete(paths);
        });
    }

    async executeDelete(paths) {
        try {
            const res = await API.delete(paths);
            if (res.success && res.success.length) {
                this.toast(`成功删除 ${res.success.length} 张图片`, 'success');
                const deletedSet = new Set(res.success);
                deletedSet.forEach(p => this.state.selected.delete(p));
                this.state.results.forEach(grp => {
                    grp.images = grp.images.filter(img => !deletedSet.has(img.path));
                });
                this.state.results = this.state.results.filter(grp => grp.images.length >= 2);
                if (this.state.results.length > 0) {
                    this.renderResults();
                    this.updateStats();
                } else {
                    this.state.results = [];
                    this.showView('nodupes');
                    this.e.statsPanel.hidden = true;
                }
                this.loadCacheList();
            }
            if (res.failed && res.failed.length) {
                this.toast(`${res.failed.length} 张删除失败`, 'error');
            }
        } catch (err) {
            this.toast('删除请求失败', 'error');
        }
    }

    showConfirm(msg, callback) {
        this.e.confirmMsg.textContent = msg;
        this.e.confirmModal.classList.add('active');
        this.confirmCallback = callback;
    }

    hideConfirm() {
        this.e.confirmModal.classList.remove('active');
        this.confirmCallback = null;
    }

    showPreview(groupId, index, filename, sizeStr, imgPath) {
        const group = this.state.results.find(g => g.group_id === groupId);
        if (!group || !group.images.length) return;

        this.state.preview = {
            groupId: groupId,
            index: index,
            images: group.images
        };

        const img = group.images[index];
        const imgUrl = API.image(img.path);
        this.e.previewImage.src = imgUrl;
        this.e.previewFilename.textContent = img.filename;
        this.e.previewSize.textContent = `${img.size_mb.toFixed(2)} MB  ${img.width}×${img.height}`;
        this.e.previewIndex.textContent = `${index + 1}/${group.images.length}`;

        this.e.previewPrev.style.display = group.images.length > 1 ? '' : 'none';
        this.e.previewNext.style.display = group.images.length > 1 ? '' : 'none';

        this.e.imagePreviewModal.classList.add('active');
        this.bindSwipeGesture();
    }

    navigatePreview(direction) {
        const { images, index } = this.state.preview;
        if (!images || images.length <= 1) return;

        const newIndex = index + direction;
        if (newIndex < 0 || newIndex >= images.length) return;

        this.state.preview.index = newIndex;
        const img = images[newIndex];
        const imgUrl = API.image(img.path);

        this.resetZoom();
        this.e.previewImage.style.opacity = '0';
        setTimeout(() => {
            this.e.previewImage.src = imgUrl;
            this.e.previewFilename.textContent = img.filename;
            this.e.previewSize.textContent = `${img.size_mb.toFixed(2)} MB  ${img.width}×${img.height}`;
            this.e.previewIndex.textContent = `${newIndex + 1}/${images.length}`;
            this.e.previewImage.style.opacity = '1';
        }, 120);

        this.e.previewPrev.disabled = (newIndex === 0);
        this.e.previewNext.disabled = (newIndex === images.length - 1);
    }

    bindSwipeGesture() {
        const content = this.e.imagePreviewModal.querySelector('.preview-content');
        let startX = 0;
        let startY = 0;

        const onTouchStart = (ev) => {
            startX = ev.touches[0].clientX;
            startY = ev.touches[0].clientY;
        };

        const onTouchEnd = (ev) => {
            const endX = ev.changedTouches[0].clientX;
            const endY = ev.changedTouches[0].clientY;
            const diffX = endX - startX;
            const diffY = endY - startY;

            if (Math.abs(diffX) > 50 && Math.abs(diffX) > Math.abs(diffY)) {
                if (diffX < 0) {
                    this.navigatePreview(1);
                } else {
                    this.navigatePreview(-1);
                }
            }
        };

        content.removeEventListener('touchstart', content._swipeStart);
        content.removeEventListener('touchend', content._swipeEnd);

        content._swipeStart = onTouchStart;
        content._swipeEnd = onTouchEnd;
        content.addEventListener('touchstart', onTouchStart, { passive: true });
        content.addEventListener('touchend', onTouchEnd, { passive: true });
    }

    hidePreview() {
        this.e.imagePreviewModal.classList.remove('active');
        this.e.previewImage.src = '';
        this.state.preview = { groupId: null, index: 0, images: [] };
        this.resetZoom();
    }

    toast(msg, type = 'info') {
        const el = document.createElement('div');
        el.className = `toast ${type}`;
        el.textContent = msg;
        this.e.toastContainer.appendChild(el);
        setTimeout(() => el.remove(), 3000);
    }

    toggleCachePanel() {
        const isHidden = this.e.cacheBody.hidden;
        this.e.cacheBody.hidden = !isHidden;
        this.e.cacheToggle.textContent = isHidden ? '▾' : '▸';
        if (isHidden) {
            this.loadCacheList();
        }
    }

    async loadCacheList() {
        try {
            const list = await fetch(`${BASE_PATH}/api/cache/list`).then(r => r.json());
            this.renderCacheList(list);
        } catch {
            this.e.cacheList.innerHTML = '<div class="cache-empty">加载失败</div>';
        }
    }

    renderCacheList(list) {
        if (!list.length) {
            this.e.cacheList.innerHTML = '<div class="cache-empty">暂无缓存</div>';
            return;
        }
        this.e.cacheList.innerHTML = list.map(item => {
            const shortPath = item.scan_path.length > 35
                ? '...' + item.scan_path.slice(-32)
                : item.scan_path;
            return `
            <div class="cache-item" data-dir-id="${item.dir_id || ''}">
                <div class="cache-item-info">
                    <div class="cache-item-path" title="${this.attrEscape(item.scan_path)}">${this.htmlEscape(shortPath)}</div>
                    <div class="cache-item-meta">${item.scan_time_str || ''} · ${item.group_count}组 ${item.total_images}张</div>
                </div>
                <div class="cache-item-actions">
                    <button class="btn-cache-load" title="加载结果" data-path="${this.attrEscape(item.scan_path)}">📂</button>
                    <button class="btn-cache-load-config" title="仅加载配置" data-path="${this.attrEscape(item.scan_path)}">⚙</button>
                    <button class="btn-cache-delete" title="删除缓存" data-path="${this.attrEscape(item.scan_path)}">🗑</button>
                </div>
            </div>`;
        }).join('');

        this.e.cacheList.querySelectorAll('.btn-cache-load').forEach(btn => {
            btn.onclick = (e) => {
                e.stopPropagation();
                this.loadCacheResult(btn.dataset.path);
            };
        });
        this.e.cacheList.querySelectorAll('.btn-cache-load-config').forEach(btn => {
            btn.onclick = (e) => {
                e.stopPropagation();
                this.loadCacheConfig(btn.dataset.path);
            };
        });
        this.e.cacheList.querySelectorAll('.btn-cache-delete').forEach(btn => {
            btn.onclick = (e) => {
                e.stopPropagation();
                this.clearCache(btn.dataset.path);
            };
        });
    }

    async loadCacheResult(dirPath) {
        try {
            const res = await API.loadCache(dirPath);
            this.e.scanPath.value = res.scan_path || dirPath;
            const data = await API.results();
            this.state.results = data;
            this.state.selected.clear();
            document.querySelector('.main-content').scrollTop = 0;

            if (data.length > 0) {
                this.renderResults();
                this.updateStats();
                this.showView('results');
                this.toast(`从缓存加载：发现 ${data.length} 组相似图片`, 'success');
            } else {
                this.showView('nodupes');
                this.toast('从缓存加载：未发现相似图片', 'success');
            }
        } catch (err) {
            this.toast('加载缓存失败: ' + (err.detail || err.message), 'error');
        }
    }

    async loadCacheConfig(dirPath) {
        try {
            const res = await fetch(`${BASE_PATH}/api/cache/load-config`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ dir_path: dirPath })
            }).then(r => { if (!r.ok) return r.json().then(e => Promise.reject(e)); return r.json(); });
            if (res.scan_path) {
                this.e.scanPath.value = res.scan_path;
            }
            if (res.phash_threshold != null) {
                this.e.phashSlider.value = res.phash_threshold;
                this.e.phashValue.textContent = res.phash_threshold;
            }
            if (res.ssim_threshold != null) {
                this.e.ssimSlider.value = Math.round(res.ssim_threshold * 100);
                this.e.ssimValue.textContent = res.ssim_threshold.toFixed(2);
            }
            this.toast('已加载缓存配置', 'success');
        } catch (err) {
            this.toast('加载配置失败: ' + (err.detail || err.message), 'error');
        }
    }

    async clearCache(dirPath) {
        try {
            await fetch(`${BASE_PATH}/api/cache/clear`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ dir_path: dirPath })
            }).then(r => r.json());
            this.toast('已删除缓存', 'success');
            this.loadCacheList();
        } catch {
            this.toast('删除缓存失败', 'error');
        }
    }

    async clearAllCache() {
        this.showConfirm('确认清空所有缓存？此操作无法撤销。', async () => {
            this.hideConfirm();
            try {
                await fetch(`${BASE_PATH}/api/cache/clear`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ dir_path: null })
                }).then(r => r.json());
                this.toast('已清空所有缓存', 'success');
                this.loadCacheList();
            } catch {
                this.toast('清空缓存失败', 'error');
            }
        });
    }

    pathToId(path) {
        return btoa(unescape(encodeURIComponent(path))).replace(/[+/=]/g, c => ({'+':'-','/':'_','=':''}[c] || c));
    }

    attrEscape(str) {
        return str.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    htmlEscape(str) {
        return this.attrEscape(str);
    }

    // === 缩放/平移 ===

    initZoomPan() {
        const img = this.e.previewImage;
        let dragging = false;
        let startX = 0;
        let startY = 0;
        let pinchStartDist = 0;
        let pinchStartScale = 1;
        let panLastX = null;
        let panLastY = null;

        const MIN_SCALE = 1;
        const MAX_SCALE = 4;

        const clampScale = (s) => Math.max(MIN_SCALE, Math.min(MAX_SCALE, s));

        // 滚轮缩放（桌面端，以鼠标位置为中心）
        img.addEventListener('wheel', (ev) => {
            ev.preventDefault();
            const factor = ev.deltaY > 0 ? 0.9 : 1.1;
            const newScale = clampScale(this._zoom.scale * factor);

            // 以鼠标位置为中心缩放
            const rect = img.getBoundingClientRect();
            const cx = ev.clientX - rect.left - rect.width / 2;
            const cy = ev.clientY - rect.top - rect.height / 2;
            const ratio = newScale / this._zoom.scale;
            this._zoom.x = cx - ratio * (cx - this._zoom.x);
            this._zoom.y = cy - ratio * (cy - this._zoom.y);
            this._zoom.scale = newScale;
            this.applyZoom();
        }, { passive: false });

        // 鼠标拖拽平移
        img.addEventListener('mousedown', (ev) => {
            if (this._zoom.scale > 1) {
                dragging = true;
                startX = ev.clientX - this._zoom.x;
                startY = ev.clientY - this._zoom.y;
                img.style.cursor = 'grabbing';
                ev.preventDefault();
            }
        });

        window.addEventListener('mousemove', (ev) => {
            if (!dragging) return;
            this._zoom.x = ev.clientX - startX;
            this._zoom.y = ev.clientY - startY;
            this.applyZoom();
        });

        window.addEventListener('mouseup', () => {
            dragging = false;
            img.style.cursor = this._zoom.scale > 1 ? 'grab' : '';
        });

        // 双击切换缩放
        img.addEventListener('dblclick', () => {
            if (this._zoom.scale > 1) {
                this.resetZoom();
            } else {
                this._zoom.scale = 2;
                this._zoom.x = 0;
                this._zoom.y = 0;
                this.applyZoom();
            }
        });

        // 触摸：双指缩放
        let pinchActive = false;

        img.addEventListener('touchstart', (ev) => {
            if (ev.touches.length === 2) {
                pinchActive = true;
                ev.preventDefault();
            } else if (ev.touches.length === 1 && this._zoom.scale > 1) {
                panLastX = ev.touches[0].clientX;
                panLastY = ev.touches[0].clientY;
            }
        }, { passive: false });

        img.addEventListener('touchmove', (ev) => {
            if (ev.touches.length === 2 && pinchActive) {
                ev.preventDefault();
                const dist = this._pinchDistance(ev.touches);
                const mid = this._pinchMidpoint(ev.touches);

                // 首次 touchmove 初始化基准值
                if (pinchStartDist === 0) {
                    pinchStartDist = dist;
                    pinchStartScale = this._zoom.scale;
                    return;
                }

                // 线性映射
                const newScale = clampScale(pinchStartScale * (dist / pinchStartDist));

                // 以捏合中点为中心缩放（相对图片中心）
                const rect = img.getBoundingClientRect();
                const cx = mid.x - rect.left - rect.width / 2;
                const cy = mid.y - rect.top - rect.height / 2;
                const ratio = newScale / this._zoom.scale;
                this._zoom.x = cx - ratio * (cx - this._zoom.x);
                this._zoom.y = cy - ratio * (cy - this._zoom.y);

                this._zoom.scale = newScale;
                this.applyZoom();
            } else if (ev.touches.length === 1 && this._zoom.scale > 1 && panLastX !== null) {
                const touch = ev.touches[0];
                this._zoom.x += touch.clientX - panLastX;
                this._zoom.y += touch.clientY - panLastY;
                panLastX = touch.clientX;
                panLastY = touch.clientY;
                this.applyZoom();
            }
        }, { passive: false });

        img.addEventListener('touchend', (ev) => {
            if (ev.touches.length < 2) {
                panLastX = null;
                panLastY = null;
                pinchActive = false;
                pinchStartDist = 0;
            }
        });
    }

    _pinchDistance(touches) {
        const dx = touches[0].clientX - touches[1].clientX;
        const dy = touches[0].clientY - touches[1].clientY;
        return Math.sqrt(dx * dx + dy * dy);
    }

    _pinchMidpoint(touches) {
        return {
            x: (touches[0].clientX + touches[1].clientX) / 2,
            y: (touches[0].clientY + touches[1].clientY) / 2
        };
    }

    applyZoom() {
        const img = this.e.previewImage;
        img.style.transformOrigin = 'center center';
        img.style.transform = `translate(${this._zoom.x}px, ${this._zoom.y}px) scale(${this._zoom.scale})`;
        img.style.cursor = this._zoom.scale > 1 ? 'grab' : '';
    }

    resetZoom() {
        this._zoom = { scale: 1, x: 0, y: 0 };
        const img = this.e.previewImage;
        img.style.transform = '';
        img.style.transformOrigin = '';
        img.style.cursor = '';
    }
}

document.addEventListener('DOMContentLoaded', () => { window.app = new App(); });
