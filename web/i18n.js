export const lang=localStorage.lang==='en'?'en':'zh'
export const t=(zh,en)=>lang==='zh'?zh:en
export const roles=['hub','executor','advisor','scout']
export const name=r=>r[0].toUpperCase()+r.slice(1)
export const color={hub:'#38bdf8',executor:'#34d399',advisor:'#fbbf24',scout:'#fb7185'}
export const model={hub:'Gemini',executor:'Codex',advisor:'Claude',scout:'Grok'}
export const label={
 ready:t('已重置 · 待激活','Reset · Ready'),awaiting_confirm:t('待确认','Awaiting confirmation'),
 unavailable:t('不可用','Unavailable'),
 dispatched:t('已派单','Dispatched'),completed:t('待验收','Review'),verified:t('已验收','Verified'),
 rework:t('返工','Rework'),cancelled:t('已取消','Cancelled'),verify:t('验收','Verify'),
 cancel:t('取消任务','Cancel'),complete:t('提交回执','Complete'),approve:t('批准','Approve'),
 reject:t('拒绝','Reject'),defer:t('暂缓','Defer'),ok:t('充足','Healthy'),unknown:t('未知','Unknown'),
 tight:t('紧张','Tight'),fused:t('熔断','Fused'),pending:t('待决策','Pending'),
 all:t('全部','All'),active:t('进行中','Active'),demo:t('演示','Demo'),simulated:t('演练','Drill'),
 online:t('在线','Online'),offline:t('离线','Offline'),stale:t('过期','Stale'),missing:t('未配置','Unset'),
 project_kickoff_plan:t('项目启动','Project kickoff'),event_plan:t('事件计划','Event plan'),
 major_plan_fork:t('重大分叉','Major fork'),visual_or_tone:t('视觉或语气','Visual or tone'),
 rework_arbitration:t('返工仲裁','Rework arbitration'),release_review:t('发布审核','Release review')
}
