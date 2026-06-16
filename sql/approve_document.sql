DECLARE
  inJobID                NUMBER;
  inJobName              VARCHAR2(80)  := 'MANAGE DOCUMENT';
  inJobProcess           VARCHAR2(180) := 'REQUEST_APPROVE_DOCUMENT';
  v_Log_Debug            NUMBER := 128;

  l_return               BOOLEAN := TRUE;
  v_error_msg            VARCHAR2(500);
  v_error_code           VARCHAR2(20);

  ERROR_VALIDATION       EXCEPTION;
  v_out_custom           VARCHAR2(1);
BEGIN
  -- :app_user replaces APEX V('APP_USER') so the block runs outside an APEX session.
  DM_JOBLOG.JOB_START('FM', inJobID, inJobName, inJobProcess, NULL, inJobProcess, NVL(:app_user, USER));

  FOR i IN (
        SELECT rowid AS row_id,
               trans              , document_status    ,
               agreement_id       , bp_name            ,
               document_number    , document_type      ,
               cash_flow          , statement_direction,
               trans_type         ,
               dispute_records --DRMI
          FROM FM_DOCUMENT_TRANS_SELECTED_TMP
         WHERE created_by = :app_user AND status IS NULL
       )
  LOOP
    -------------Start - Validation-------------------

    DM_JOBLOG.JOB_LOG(inJobID, inJobName, inJobProcess, 2, 'VIK-agreement- ' || i.agreement_id);
    v_error_msg := '';
    FM_GUI_PROCESS.APPROVE_DOCUMENT_ALLOWED(inJobID, i.trans, i.document_status, i.agreement_id, i.bp_name, i.document_number,
        i.document_type, i.cash_flow, i.statement_direction, i.trans_type, i.dispute_records,
        v_out_custom, v_error_msg);

    IF v_error_msg IS NOT NULL THEN
      RAISE ERROR_VALIDATION;
    END IF;
    -------------End - Validation-------------------

    UPDATE FM_DOCUMENT_TRANS_SELECTED_TMP a SET STATUS = 'R', JOB_ID = inJobID WHERE a.rowid = i.row_id;
    COMMIT;
  END LOOP;

  l_return := dm_scheduler.add_job (
                  p_job_name            => 'AD_APPROVE_DOCUMENT_' || inJobID
                , p_job_type            => 'STORED_PROCEDURE'
                , p_job_action          => 'FM_GUI_PROCESS.APPROVE_DOCUMENT'
                , p_start_date          => CURRENT_TIMESTAMP
                , p_repeat_interval     => 'FREQ=YEARLY; interval=1; '
                , p_end_date            => NULL
                , p_enabled             => FALSE
                , p_number_of_arguments => 2
                , p_argument_values     => inJobID || ',' || :app_user
                , p_comments            => 'Approve Documents'
                , p_auto_drop           => TRUE
                );

  v_error_code := 0;
  v_error_msg  := 'Approval Started';

  DM_JOBLOG.JOB_END_SUCCESS(inJobID, inJobName, inJobProcess, inJobProcess);

  :out_job_id    := inJobID;
  :out_error_code := v_error_code;
  :out_error_msg  := v_error_msg;
EXCEPTION
  WHEN ERROR_VALIDATION THEN
    v_error_code := 1;

    :out_job_id    := inJobID;
    :out_error_code := v_error_code;
    :out_error_msg  := v_error_msg;

  WHEN OTHERS THEN
    v_error_code := 1;
    v_error_msg  := SQLERRM;

    :out_job_id    := inJobID;
    :out_error_code := v_error_code;
    :out_error_msg  := v_error_msg;
END;
