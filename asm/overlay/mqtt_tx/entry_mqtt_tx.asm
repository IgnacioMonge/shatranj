SECTION code_user

EXTERN _mqtt_tx_send_text_ovl
EXTERN _mqtt_tx_publish_setup_ovl
EXTERN _mqtt_tx_sync_time_ovl
EXTERN _mqtt_tx_publish_presence_ovl
EXTERN _mqtt_tx_clock_retry_start_ovl
EXTERN _mqtt_tx_clock_retry_poll_ovl

IFNDEF NETCHESSZX_NEXT_BANKING
IFNDEF NETCHESSZX_SPECTRANEXT
DEFINE MQTT_TX_RTC_CLOCK_ENTRY
ENDIF
ENDIF
IFDEF MQTT_TX_RTC_CLOCK_ENTRY
EXTERN _mqtt_tx_rtc_clock_ovl
ENDIF

    DEFB 7
    DW _mqtt_tx_send_text_ovl_entry
    DW _mqtt_tx_publish_setup_ovl_entry
    DW _mqtt_tx_sync_time_ovl
    DW _mqtt_tx_publish_presence_ovl
    DW _mqtt_tx_clock_retry_start_ovl
    DW _mqtt_tx_clock_retry_poll_ovl
    DW _mqtt_tx_rtc_clock_ovl

IFNDEF MQTT_TX_RTC_CLOCK_ENTRY
; Only Classic reads its RTC through this slot (rtc_probe.asm).
_mqtt_tx_rtc_clock_ovl:
    ld l, 0
    ret
ENDIF

DEFC _mqtt_tx_send_text_ovl_entry = _mqtt_tx_send_text_ovl

DEFC _mqtt_tx_publish_setup_ovl_entry = _mqtt_tx_publish_setup_ovl
