"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
const route_1 = require("../../constants/route");
const user_auth_service_1 = require("../../services/user-auth.service");
const user_service_1 = require("../../services/user.service");
const user_1 = require("../../types/user");
const page_refresh_1 = require("../../utils/page-refresh");
const tab_bar_1 = require("../../utils/tab-bar");
function buildAssetEntries() {
    return [
        { key: 'posts', title: '我的发布', icon: '/pages/mine/assets/posts.svg', route: route_1.ROUTES.MY_CONTENT },
        { key: 'collect', title: '我的收藏', icon: '/pages/mine/assets/collect.svg', route: route_1.ROUTES.MY_COLLECT },
        { key: 'likes', title: '我的点赞', icon: '/pages/mine/assets/likes.svg', route: route_1.ROUTES.MY_LIKED },
        { key: 'history', title: '浏览历史', icon: '/pages/mine/assets/history.svg', route: route_1.ROUTES.BROWSE_HISTORY },
    ];
}
function buildFunctionEntries(statusText = '加载中') {
    return [
        {
            key: 'auth',
            title: '认证信息',
            subtitle: statusText,
            icon: '/pages/mine/assets/auth.svg',
            route: `${route_1.ROUTES.PROFILE_EDIT}?intent=verify`,
        },
    ];
}
function profileErrorDescription(res) {
    const m = (res.message && res.message.trim()) || '';
    switch (res.errorType) {
        case 'unauthorized':
            return m || '登录状态已失效，请重新进入';
        case 'network':
            return m || '请检查网络后重试';
        case 'server':
            return m || '服务暂时不可用';
        case 'invalidData':
            return m || '资料数据异常';
        default:
            return m || '请稍后重试';
    }
}
function navigateEntry(route) {
    const path = (route || '').trim();
    if (!path) {
        return;
    }
    wx.navigateTo({ url: path });
}
function profileAuthToTone(authStatus) {
    const s = authStatus ?? 0;
    if (s === 2) {
        return 'success';
    }
    if (s === 1) {
        return 'warning';
    }
    if (s === 3) {
        return 'danger';
    }
    return 'neutral';
}
function identityTypeLabel(t) {
    if (t === 1) {
        return '在校成员';
    }
    if (t === 2) {
        return '历届校友';
    }
    return '';
}
function buildIdentityLine(dept, batch) {
    const d = (dept || '').trim();
    const b = (batch || '').trim();
    if (d && b) {
        return `${d} · ${b}`;
    }
    return d || b;
}
function resolveAuthBadge(authStatusVo, profile, user) {
    const audit = authStatusVo?.auditStatus;
    const profileAuth = profile?.authStatus ?? 0;
    // 审核接口有明确状态时优先使用，避免旧主页展示态把待审/驳回误显示为通过。
    if (audit === 1) {
        return { text: '已认证', tone: 'success' };
    }
    if (audit === 0) {
        return { text: '审核中', tone: 'warning' };
    }
    if (audit === 2) {
        return { text: '审核不通过', tone: 'danger' };
    }
    if (audit === -1) {
        return { text: '未认证', tone: 'neutral' };
    }
    if (profile) {
        const s = profileAuth;
        return {
            text: (0, user_1.userProfileAuthStatusText)(s),
            tone: profileAuthToTone(s),
        };
    }
    if (user.authStatus !== undefined && user.authStatus !== null) {
        return {
            text: (0, user_1.userProfileAuthStatusText)(user.authStatus),
            tone: profileAuthToTone(user.authStatus),
        };
    }
    return { text: '', tone: 'neutral' };
}
/** 资料完整度计分字段：头像、昵称、院系、批次、实名认证通过 */
const PROFILE_COMPLETENESS_TOTAL = 5;
function hasText(v) {
    return !!(v && String(v).trim());
}
function computeProfileCompleteness(user, profile, authDetail, verified) {
    let filled = 0;
    if (hasText(user.avatarUrl)) {
        filled += 1;
    }
    if (hasText(user.nickName) || hasText(user.nickname)) {
        filled += 1;
    }
    const dept = authDetail?.quantaDepartment || profile?.quantaDepartment || user.quantaDepartment;
    if (hasText(dept)) {
        filled += 1;
    }
    const batch = authDetail?.quantaBatch || profile?.quantaBatch || user.quantaBatch;
    if (hasText(batch)) {
        filled += 1;
    }
    if (verified) {
        filled += 1;
    }
    const percent = Math.round((filled / PROFILE_COMPLETENESS_TOTAL) * 100);
    let hint = '完善后校友更容易认出你';
    if (!verified) {
        hint = '完成实名认证，解锁更多校友能力';
    }
    else if (filled < PROFILE_COMPLETENESS_TOTAL) {
        hint = '补充头像、昵称与院系信息，让资料更完整';
    }
    return { filled, percent, hint };
}
function mergeMineHeaderFields(user, authStatusVo, profile, authDetail) {
    const dept = (authDetail?.quantaDepartment && String(authDetail.quantaDepartment).trim()) ||
        (profile?.quantaDepartment && String(profile.quantaDepartment).trim()) ||
        (user.quantaDepartment && String(user.quantaDepartment).trim()) ||
        '';
    const batch = (authDetail?.quantaBatch && String(authDetail.quantaBatch).trim()) ||
        (profile?.quantaBatch && String(profile.quantaBatch).trim()) ||
        (user.quantaBatch && String(user.quantaBatch).trim()) ||
        '';
    const { text: authBadgeText, tone: authBadgeTone } = resolveAuthBadge(authStatusVo, profile, user);
    const identityTypeText = authDetail ? identityTypeLabel(authDetail.identityType) : '';
    const identityLineText = buildIdentityLine(dept, batch);
    let headerStatPosts = -1;
    let headerStatFollowing = -1;
    let headerStatFollowers = -1;
    if (profile) {
        headerStatPosts = profile.contentCount ?? 0;
        headerStatFollowing = profile.followingCount ?? 0;
        headerStatFollowers = profile.followerCount ?? 0;
    }
    return {
        headerAuthBadgeText: authBadgeText,
        headerAuthBadgeTone: authBadgeTone,
        headerIdentityTypeText: identityTypeText,
        headerIdentityLineText: identityLineText,
        headerStatPosts,
        headerStatFollowing,
        headerStatFollowers,
    };
}
Page({
    _refreshSnapshot: (0, page_refresh_1.createPageRefreshSnapshot)(),
    data: {
        navBarTotal: 91,
        userInfo: null,
        profileLoading: true,
        profileErrorType: '',
        profileErrorMessage: '',
        assetEntries: [],
        functionEntries: [],
        headerAuthBadgeText: '',
        headerAuthBadgeTone: 'neutral',
        headerIdentityTypeText: '',
        headerIdentityLineText: '',
        headerStatPosts: -1,
        headerStatFollowing: -1,
        headerStatFollowers: -1,
        profileCompletenessVisible: false,
        profileCompletenessPercent: 0,
        profileCompletenessFilled: 0,
        profileCompletenessTotal: PROFILE_COMPLETENESS_TOTAL,
        profileCompletenessHint: '',
        profileAuthVerified: false,
    },
    onLoad() {
        this.setData({
            assetEntries: buildAssetEntries(),
            functionEntries: buildFunctionEntries(),
        });
        void this.loadUserProfile();
    },
    onNavMetrics(e) {
        const totalHeight = Number(e.detail.totalHeight);
        if (Number.isFinite(totalHeight) && totalHeight > 0) {
            this.setData({ navBarTotal: totalHeight });
        }
    },
    onShow() {
        this.syncTabBarState();
        void (0, tab_bar_1.refreshCustomTabBarUnread)(this);
        if ((0, page_refresh_1.shouldReloadOnShow)(this._refreshSnapshot, ['userProfile', 'userAuth'])) {
            (0, page_refresh_1.markRefreshConsumed)(this._refreshSnapshot, ['userProfile', 'userAuth']);
            void this.loadUserProfile();
        }
    },
    onProfileRetry() {
        void this.loadUserProfile();
    },
    onProfileEdit() {
        wx.navigateTo({ url: route_1.ROUTES.PROFILE_EDIT });
    },
    onCompletenessTap() {
        const url = this.data.profileAuthVerified
            ? route_1.ROUTES.PROFILE_EDIT
            : `${route_1.ROUTES.PROFILE_EDIT}?intent=verify`;
        wx.navigateTo({ url });
    },
    onAssetTap(e) {
        const key = e.currentTarget.dataset.key;
        const entry = this.data.assetEntries.find((item) => item.key === key);
        if (entry?.route) {
            navigateEntry(entry.route);
        }
    },
    onAuthTap() {
        const entry = this.data.functionEntries[0];
        if (entry?.route) {
            navigateEntry(entry.route);
        }
    },
    async loadUserProfile() {
        this.setData({
            profileLoading: true,
            profileErrorType: '',
            profileErrorMessage: '',
            functionEntries: buildFunctionEntries(),
        });
        const [infoRes, authRes] = await Promise.all([(0, user_service_1.getUserInfo)(), (0, user_auth_service_1.getAuthStatus)()]);
        if (!infoRes.ok) {
            this.setData({
                profileLoading: false,
                profileErrorType: infoRes.errorType,
                profileErrorMessage: profileErrorDescription(infoRes),
                userInfo: null,
                headerAuthBadgeText: '',
                headerAuthBadgeTone: 'neutral',
                headerIdentityTypeText: '',
                headerIdentityLineText: '',
                headerStatPosts: -1,
                headerStatFollowing: -1,
                headerStatFollowers: -1,
                profileCompletenessVisible: false,
                profileCompletenessPercent: 0,
                profileCompletenessFilled: 0,
                profileCompletenessHint: '',
                profileAuthVerified: false,
                functionEntries: buildFunctionEntries('暂不可用'),
            });
            return;
        }
        const user = infoRes.data;
        const uidRaw = user.userId === undefined || user.userId === null ? NaN : Number(user.userId);
        let profile = null;
        if (Number.isFinite(uidRaw) && uidRaw > 0) {
            const pr = await (0, user_service_1.getUserProfile)(uidRaw);
            if (pr.ok) {
                profile = pr.data;
            }
        }
        let authDetail = null;
        const audit = authRes.ok ? authRes.data?.auditStatus : undefined;
        if (authRes.ok && audit === 1) {
            const dr = await (0, user_auth_service_1.getAuthDetail)();
            if (dr.ok) {
                authDetail = dr.data;
            }
        }
        const authStatusVo = authRes.ok ? authRes.data ?? null : null;
        const headerFields = mergeMineHeaderFields(user, authStatusVo, profile, authDetail);
        const profileAuthVerified = headerFields.headerAuthBadgeTone === 'success';
        const completeness = computeProfileCompleteness(user, profile, authDetail, profileAuthVerified);
        (0, page_refresh_1.markRefreshConsumed)(this._refreshSnapshot, ['userProfile', 'userAuth']);
        this.setData({
            profileLoading: false,
            profileErrorType: '',
            profileErrorMessage: '',
            userInfo: user,
            ...headerFields,
            profileCompletenessVisible: completeness.filled < PROFILE_COMPLETENESS_TOTAL,
            profileCompletenessPercent: completeness.percent,
            profileCompletenessFilled: completeness.filled,
            profileCompletenessHint: completeness.hint,
            profileAuthVerified,
            functionEntries: buildFunctionEntries(String(headerFields.headerAuthBadgeText || '暂不可用')),
        });
    },
    syncTabBarState() {
        (0, tab_bar_1.syncCustomTabBarSelected)(this, 3);
    },
});
