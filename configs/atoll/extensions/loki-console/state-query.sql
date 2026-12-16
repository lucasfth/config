-- Pinned to one Gimle session; the sidecar injects LOKI_CONSOLE_SESSION_ID into the session placeholder below.
SELECT json_object(
  'session', (SELECT json_object('id',s.id,'title',COALESCE(NULLIF(s.title,''),NULLIF(s.display_name,''),'(untitled)'),'source',s.source,'model',s.model,'messages',s.message_count,'lastActivity',s.last_activity_at,'ended',s.ended_at) FROM sessions s WHERE s.id = '__SESSION_ID__'),
  'messages', (SELECT json_group_array(json_object('role',m.role,'content',substr(COALESCE(m.content,''),1,600),'ts',m.timestamp)) FROM (SELECT role,content,timestamp FROM messages m2 WHERE m2.session_id='__SESSION_ID__' AND m2.role IN ('user','assistant') AND m2.active=1 ORDER BY m2.id DESC LIMIT 14) m),
  'now', strftime('%s','now'));
