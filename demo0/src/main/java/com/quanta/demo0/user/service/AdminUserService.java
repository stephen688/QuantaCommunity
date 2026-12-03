package com.quanta.demo0.user.service;

import com.quanta.demo0.user.dto.UserAdminQueryDTO;
import com.quanta.demo0.platform.common.result.PageResult;
import com.quanta.demo0.user.vo.AdminUserDetailVO;
import com.quanta.demo0.user.vo.UserAccessSyncVO;

public interface AdminUserService {

    PageResult pageQuery(UserAdminQueryDTO query);

    AdminUserDetailVO getDetailById(Long id);

    /** 提交封禁状态及可靠同步任务。 */
    UserAccessSyncVO banUser(Long userId);

    /** 提交解封状态及可靠同步任务。 */
    UserAccessSyncVO unbanUser(Long userId);

    /** 查询账号最新的同步状态及事件定位信息。 */
    UserAccessSyncVO getAccessSync(Long userId);
}
