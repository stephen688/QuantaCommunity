export interface TopicItem {
  id: string
  label: string
  group: 'tech' | 'career' | 'study' | 'life'
  desc: string
  aliases: string[]
  iconKey: string
}

/** 严格 1:1 对齐后端 demo0/src/main/resources/recommend-topics.json 全部 26 个官方话题 */
export const OFFICIAL_TOPICS: TopicItem[] = [
  {
    id: 'career_internship',
    label: '求职实习',
    group: 'career',
    desc: '暑期实习内推直达、秋招面经复盘、简历打磨与 Offer 选择对比。',
    aliases: ['求职', '简历', '面试', '招聘', '实习'],
    iconKey: 'sec-1',
  },
  {
    id: 'software_technology',
    label: '软件技术',
    group: 'tech',
    desc: '后端架构、AI 工程与 RAG、前端工程化、高并发与数据库调优。',
    aliases: ['编程', '开发', '软件开发', 'AI应用', '人工智能应用'],
    iconKey: 'sec-2',
  },
  {
    id: 'research_project',
    label: '科研项目',
    group: 'tech',
    desc: '实验室课题、论文发表、Agent 与向量检索评测、开源项目实战。',
    aliases: ['科研', '实验', '论文', '研究方法'],
    iconKey: 'sec-3',
  },
  {
    id: 'experience_sharing',
    label: '经验分享',
    group: 'career',
    desc: '历届 Quanta 成员转行、工作成长、项目复盘与实用工具沉淀。',
    aliases: ['经验', '学习经验', '工作经验', '实习经验'],
    iconKey: 'sec-4',
  },
  {
    id: 'further_education',
    label: '升学规划',
    group: 'study',
    desc: '保研夏令营时间线、导师套磁、考研复盘及香港/海外硕士申请。',
    aliases: ['升学', '考研', '保研', '留学'],
    iconKey: 'sec-5',
  },
  {
    id: 'club_activity',
    label: '社团活动',
    group: 'life',
    desc: 'Quanta 成员日常、母校返校随拍、技术沙龙与城市校友线下聚会。',
    aliases: ['社团', '组织活动', '社团活动'],
    iconKey: 'sec-6',
  },
  {
    id: 'course_study',
    label: '课程学业',
    group: 'study',
    desc: '操作系统、计网、编译原理、数据库实验与课程设计选题交流。',
    aliases: ['课程', '作业', '考试', '期末'],
    iconKey: 'quick-5',
  },
  {
    id: 'campus_policy',
    label: '校务政策',
    group: 'life',
    desc: '选课规则、奖学金评定、毕业要求与校园新规答疑解惑。',
    aliases: ['校务政策', '校园规则', '学校政策'],
    iconKey: 'quick-1',
  },
  {
    id: 'campus_services',
    label: '校园办事',
    group: 'life',
    desc: '自习室开放、成绩单与在读证明办理、校园卡及返校实用攻略。',
    aliases: ['校园办事', '办事流程', '材料办理'],
    iconKey: 'quick-2',
  },
  {
    id: 'housing',
    label: '宿舍住宿',
    group: 'life',
    desc: '校内宿舍体验、实习异地租房避坑与同城校友合租信息。',
    aliases: ['宿舍', '租房', '租住', '住宿'],
    iconKey: 'quick-3',
  },
  {
    id: 'dining',
    label: '食堂餐饮',
    group: 'life',
    desc: '各食堂窗口测评、返校必吃老味道与周边探店推荐。',
    aliases: ['食堂', '餐饮', '吃饭'],
    iconKey: 'quick-4',
  },
  {
    id: 'transport',
    label: '出行交通',
    group: 'life',
    desc: '校车时刻表、地铁通勤路线、机场高铁接驳与拼车互助。',
    aliases: ['公交', '通勤', '交通', '出行'],
    iconKey: 'quick-5',
  },
  {
    id: 'saving',
    label: '消费省钱',
    group: 'life',
    desc: '学生教育优惠、云服务器白嫖、数码性价比与生活省钱技巧。',
    aliases: ['消费', '优惠', '省钱', '性价比'],
    iconKey: 'quick-6',
  },
  {
    id: 'second_hand',
    label: '二手闲置',
    group: 'life',
    desc: '毕业清书架、教材原版书、外设数码与校内同城校友互助。',
    aliases: ['二手', '闲置', '二手交易'],
    iconKey: 'quick-6',
  },
  {
    id: 'basketball',
    label: '篮球',
    group: 'life',
    desc: '校内野球约战、校友城市篮球赛与球场信息共享。',
    aliases: ['篮球运动'],
    iconKey: 'quick-4',
  },
  {
    id: 'football',
    label: '足球',
    group: 'life',
    desc: '七人制/十一人制校友足球局、装备交流与看球活动。',
    aliases: ['足球运动'],
    iconKey: 'quick-4',
  },
  {
    id: 'badminton',
    label: '羽毛球',
    group: 'life',
    desc: '校内外羽毛球搭子招募、订场拼场与同城校友周末局。',
    aliases: ['羽毛球运动'],
    iconKey: 'quick-4',
  },
  {
    id: 'table_tennis',
    label: '乒乓球',
    group: 'life',
    desc: '校内体育馆球友约练、底板胶皮讨论与同城球局。',
    aliases: ['乒乓球运动'],
    iconKey: 'quick-4',
  },
  {
    id: 'running',
    label: '跑步',
    group: 'life',
    desc: '西操场夜跑打卡、城市公园拉练与半马/全马备赛交流。',
    aliases: ['跑步运动'],
    iconKey: 'quick-4',
  },
  {
    id: 'swimming',
    label: '游泳',
    group: 'life',
    desc: '泳池开放时段、动作纠正与同城游泳打卡搭子。',
    aliases: ['游泳运动'],
    iconKey: 'quick-4',
  },
  {
    id: 'strength_training',
    label: '力量训练',
    group: 'life',
    desc: '健身房器械计划、减脂增肌饮食与程序员体态改善。',
    aliases: ['器械训练', '抗阻训练', '力量训练'],
    iconKey: 'quick-4',
  },
  {
    id: 'gaming',
    label: '游戏娱乐',
    group: 'life',
    desc: '主机/PC 联机开黑、独立游戏安利与校友电竞水友赛。',
    aliases: ['游戏', '电竞', '娱乐'],
    iconKey: 'quick-8',
  },
  {
    id: 'music_arts',
    label: '音乐文艺',
    group: 'life',
    desc: 'Livehouse 演出、乐器排练、摄影展览与设计灵感交流。',
    aliases: ['音乐', '文艺', '艺术活动'],
    iconKey: 'quick-7',
  },
  {
    id: 'reading_film',
    label: '阅读影视',
    group: 'life',
    desc: '技术经典书单、人文随笔、播客与好电影分享。',
    aliases: ['阅读', '电影', '影视', '看书'],
    iconKey: 'quick-7',
  },
  {
    id: 'relationships',
    label: '人际交往',
    group: 'life',
    desc: '团队协作沟通、导师/同事相处与跨届校友社交心得。',
    aliases: ['人际关系', '沟通', '交往'],
    iconKey: 'quick-8',
  },
  {
    id: 'psychological_adjustment',
    label: '心理调适',
    group: 'life',
    desc: '秋招/科研焦虑缓解、作息调整与彼此打气的树洞角落。',
    aliases: ['压力应对', '心理调适', '情绪调节'],
    iconKey: 'quick-8',
  },
]

export interface HomeZoneShortcut {
  id: string
  name: string
  iconIndex: number
  route: string
  query?: Record<string, string>
}

export const HOME_ZONES: HomeZoneShortcut[] = [
  { id: 'career_internship', name: '求职实习', iconIndex: 1, route: '/topics', query: { topic: 'career_internship' } },
  { id: 'software_technology', name: '软件技术', iconIndex: 2, route: '/topics', query: { topic: 'software_technology' } },
  { id: 'research_project', name: '科研项目', iconIndex: 3, route: '/topics', query: { topic: 'research_project' } },
  { id: 'experience_sharing', name: '经验分享', iconIndex: 4, route: '/topics', query: { topic: 'experience_sharing' } },
  { id: 'further_education', name: '升学规划', iconIndex: 5, route: '/topics', query: { topic: 'further_education' } },
  { id: 'club_activity', name: '社团活动', iconIndex: 6, route: '/topics', query: { topic: 'club_activity' } },
]
