package com.quanta.demo0.notification.service.impl;

import com.github.pagehelper.Page;
import com.github.pagehelper.PageHelper;
import com.quanta.demo0.notification.entity.Notification;
import com.quanta.demo0.notification.mapper.NotificationMapper;
import com.quanta.demo0.notification.vo.NotificationUnreadCountsVO;
import com.quanta.demo0.platform.common.result.PageVO;
import com.quanta.demo0.platform.security.context.BaseContext;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.time.LocalDateTime;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertSame;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class NotificationServiceImplTest {

    private static final Long USER_ID = 42L;

    @Mock
    private NotificationMapper notificationMapper;

    @InjectMocks
    private NotificationServiceImpl notificationService;

    @BeforeEach
    void setUp() {
        BaseContext.setCurrentId(USER_ID);
    }

    @AfterEach
    void tearDown() {
        PageHelper.clearPage();
        BaseContext.removeCurrentId();
    }

    @Test
    void pageNotificationsPassesAuditCategoryWithCurrentUserToMapper() {
        Page<Notification> page = new Page<>(1, 10);
        page.add(Notification.builder()
                .id(7L)
                .recipientUserId(USER_ID)
                .type("CONTENT_AUDIT_RESULT")
                .content("审核通过")
                .isRead(0)
                .createTime(LocalDateTime.of(2026, 10, 7, 12, 0))
                .build());
        page.setTotal(1);
        when(notificationMapper.pageByUserId(USER_ID, "audit")).thenReturn(page);

        PageVO<?> result = notificationService.pageNotifications(1, 10, "audit");

        assertEquals(1L, result.getTotal());
        assertEquals(1, result.getList().size());
        verify(notificationMapper).pageByUserId(USER_ID, "audit");
    }

    @Test
    void pageNotificationsWithoutCategoryKeepsLegacyUnfilteredCall() {
        Page<Notification> page = new Page<>(1, 10);
        page.setTotal(0);
        when(notificationMapper.pageByUserId(USER_ID, null)).thenReturn(page);

        PageVO<?> result = notificationService.pageNotifications(1, 10);

        assertEquals(0L, result.getTotal());
        verify(notificationMapper).pageByUserId(USER_ID, null);
    }

    @Test
    void getUnreadCountsUsesOneCurrentUserAggregateQuery() {
        NotificationUnreadCountsVO expected = NotificationUnreadCountsVO.builder()
                .like(2L)
                .follow(3L)
                .comment(4L)
                .audit(5L)
                .other(6L)
                .build();
        when(notificationMapper.countUnreadByCategory(USER_ID)).thenReturn(expected);

        NotificationUnreadCountsVO result = notificationService.getUnreadCounts();

        assertSame(expected, result);
        verify(notificationMapper).countUnreadByCategory(USER_ID);
        verify(notificationMapper, never()).countUnreadByUserId(USER_ID);
    }

    @Test
    void getUnreadCountKeepsLegacySingleNumberContract() {
        when(notificationMapper.countUnreadByUserId(USER_ID)).thenReturn(9);

        assertEquals(9, notificationService.getUnreadCount());

        verify(notificationMapper).countUnreadByUserId(USER_ID);
        verify(notificationMapper, never()).countUnreadByCategory(USER_ID);
    }
}
