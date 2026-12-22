#ifndef GATE_H
#define GATE_H
#include <stdint.h>
/* Lớp ký tự và loại token; gate.sasm, gate_x64.S, gate_a64.S dùng cùng giá trị. */
enum { SP = 1, DG = 2, ID = 4, CT = 8, QT = 16, RL = 32, DT = 64 };
enum { TK_NUMBER = 1, TK_NAME, TK_STRING, TK_OP, TK_BAD };
typedef struct { uint64_t key, value; } gate_slot;
typedef struct { gate_slot *slots; uint64_t mask; } gate_map;
typedef struct { uint32_t kind, start, len; } gate_token;
/* map_slot: ô chứa key, hoặc ô trống để chèn. find: vị trí hoặc -1. lex: con trỏ sau token cuối. */
#define GATE(p) \
    uint64_t *p##_map_slot(const gate_map *, uint64_t); \
    int64_t p##_find(const uint16_t *, uint64_t, const uint16_t *, uint64_t); \
    gate_token *p##_lex(const uint16_t *, uint64_t, gate_token *);
GATE(c) GATE(s) GATE(h)
#endif
