BEGIN;
GRANT EXECUTE ON FUNCTION public.w6_hard_close_one(), public.w6_expire_proposal_one() TO sabi_classroom_worker;
GRANT EXECUTE ON FUNCTION public.w5_finish_one_end(), public.w5_extend_one(), public.materialize_evaluation_reminder(),
  public.w6_resolve_due_reminder(), public.w6_materialize_notification(), public.w7_scan_due(uuid),
  public.w7_materialize_notification(), public.w6b_materialize_notice(), public.claim_notification_push_v2(uuid),
  public.finish_notification_push(uuid,uuid,text,text) TO sabi_push_worker;
REVOKE EXECUTE ON FUNCTION public.w6_hard_close_one(), public.w6_expire_proposal_one(),
  public.w5_finish_one_end(), public.w5_extend_one(), public.materialize_evaluation_reminder(),
  public.w6_resolve_due_reminder(), public.w6_materialize_notification(), public.w7_scan_due(uuid),
  public.w7_materialize_notification(), public.w6b_materialize_notice(), public.claim_notification_push_v2(uuid),
  public.finish_notification_push(uuid,uuid,text,text), public.claim_notification_push(uuid)
  FROM PUBLIC, sabi_app, sabi_invitation_worker;
SELECT public.w6b_set_media_gate(false);
COMMIT;