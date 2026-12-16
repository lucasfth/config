SELECT json_object(
  'session', (SELECT json_object('id',s.id,'title',COALESCE(NULLIF(s.title,''),NULLIF(s.display_name,''),'(untitled)'),'source',s.source,'model',s.model,'messages',s.message_count,'lastActivity',s.last_activity_at,'ended',s.ended_at) FROM sessions s WHERE s.source<>'cron' ORDER BY COALESCE(s.last_activity_at,s.started_at) DESC LIMIT 1),
  'messages', (SELECT json_group_array(json_object('role',m.role,'content',substr(COALESCE(m.content,''),1,600),'ts',m.timestamp)) FROM (SELECT role,content,timestamp FROM messages m2 WHERE m2.session_id=(SELECT s.id FROM sessions s WHERE s.source<>'cron' ORDER BY COALESCE(s.last_activity_at,s.started_at) DESC LIMIT 1) AND m2.role IN ('user','assistant') AND m2.active=1 ORDER BY m2.id DESC LIMIT 14) m),
  'now', strftime('%s','now'));
