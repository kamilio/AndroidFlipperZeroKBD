#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <assert.h>
#include <string.h>
#define furi_check assert
#define FuriStatusOk 0
#define FuriWaitForever UINT32_MAX
typedef struct {unsigned count; unsigned char items[64][16];} FuriMessageQueue;
static inline int furi_message_queue_put(FuriMessageQueue* q,const void* p,uint32_t timeout){(void)timeout;if(q->count==64)return 1;memcpy(q->items[q->count++],p,12);return 0;}
static inline int furi_message_queue_reset(FuriMessageQueue* q){q->count=0;return 0;}
