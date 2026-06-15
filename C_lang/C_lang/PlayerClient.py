import asyncio
import random
from time import perf_counter
from typing import List, Optional, Tuple, Set, FrozenSet

import websockets

from blocks_duo.Block import Block
from blocks_duo.BlockRotation import BlockRotation
from blocks_duo.BlockType import BlockType

FIRST_ACTION_P1 = 'R055'
FIRST_ACTION_P2 = 'R488'
TIME_LIMIT_SEC  = 8.5
BOARD_SIZE      = 14
ROW_IDS         = ['1','2','3','4','5','6','7','8','9','A','B','C','D','E']
ALL_BLOCK_TYPES = [b for b in BlockType if b != BlockType.X]

def get_cell_sets(block_map, px: int, py: int) -> Tuple[FrozenSet[Tuple[int, int]], FrozenSet[Tuple[int, int]], FrozenSet[Tuple[int, int]]]:
    cells = set()
    sy = len(block_map)
    sx = len(block_map[0])

    for y in range(sy):
        for x in range(sx):
            if block_map[y][x]:
                cells.add((px + x, py + y))

    edges = set()
    corners = set()

    for cx, cy in cells:
        for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < BOARD_SIZE and 0 <= ny < BOARD_SIZE:
                edges.add((nx, ny))
        for dx, dy in [(-1, -1), (-1, 1), (1, -1), (1, 1)]:
            nx, ny = cx + dx, cy + dy
            if 0 <= nx < BOARD_SIZE and 0 <= ny < BOARD_SIZE:
                corners.add((nx, ny))

    edges -= cells
    corners -= cells
    corners -= edges

    return frozenset(cells), frozenset(edges), frozenset(corners)

print("[info] 起動時キャッシュ構築開始（数秒かかります）...")
MOVE_CACHE = {}
for bt in ALL_BLOCK_TYPES:
    MOVE_CACHE[bt] = []
    seen = set()
    rots = range(8) if bt == BlockType.R else range(4)
    for rot_val in rots:
        try:
            b = Block(bt, BlockRotation(rot_val))
        except Exception:
            continue

        mat = tuple(tuple(r) for r in b.block_map)
        if mat in seen:
            continue
        seen.add(mat)

        sy, sx = b.shape_y, b.shape_x
        for py in range(BOARD_SIZE - sy + 1):
            for px in range(BOARD_SIZE - sx + 1):
                cells, edges, corners = get_cell_sets(b.block_map, px, py)
                action_str = f"{bt.value}{rot_val}{ROW_IDS[px]}{ROW_IDS[py]}"
                MOVE_CACHE[bt].append((bt, rot_val, px, py, cells, edges, corners, action_str))
print("[info] キャッシュ構築完了。")

def parse_board_to_cells(board_str: str) -> Tuple[Set[Tuple[int, int]], Set[Tuple[int, int]]]:
    p1_cells = set()
    p2_cells = set()
    for y, line in enumerate(board_str.strip().split('\n')[1:]):
        for x, ch in enumerate(line[1:]):
            if ch == 'o':
                p1_cells.add((x, y))
            elif ch == 'x':
                p2_cells.add((x, y))
    return p1_cells, p2_cells

def decode_action(action_str: str) -> BlockType:
    return BlockType(action_str[0])

def get_legal_moves_cells(p1_cells: set, p2_cells: set, p_num: int, usable: List[BlockType]) -> List[Tuple]:
    legal = []
    occupied = p1_cells | p2_cells
    my_cells = p1_cells if p_num == 1 else p2_cells

    for bt in usable:
        for move in MOVE_CACHE[bt]:
            cells, edges, corners = move[4], move[5], move[6]

            if cells.isdisjoint(occupied) and edges.isdisjoint(my_cells) and not corners.isdisjoint(my_cells):
                legal.append(move)
    return legal

def sample_move_fast(p1_cells: set, p2_cells: set, p_num: int, usable: List[BlockType]) -> Optional[Tuple]:
    occupied = p1_cells | p2_cells
    my_cells = p1_cells if p_num == 1 else p2_cells

    candidates = list(usable)
    random.shuffle(candidates)

    for bt in candidates:
        moves = MOVE_CACHE[bt]
        if not moves: continue
        start_idx = random.randint(0, len(moves) - 1)
        for i in range(len(moves)):
            idx = (start_idx + i) % len(moves)
            move = moves[idx]
            cells, edges, corners = move[4], move[5], move[6]
            if cells.isdisjoint(occupied) and edges.isdisjoint(my_cells) and not corners.isdisjoint(my_cells):
                return move
    return None

def playout(p1_cells: set, p2_cells: set, current_p: int, self_p: int, u1: List[BlockType], u2: List[BlockType]) -> int:
    active = {1: True, 2: True}
    curr = current_p

    while active[1] or active[2]:
        if active[curr]:
            usable = u1 if curr == 1 else u2
            move = sample_move_fast(p1_cells, p2_cells, curr, usable)
            if move:
                bt, cells = move[0], move[4]
                if curr == 1:
                    p1_cells = p1_cells | cells
                else:
                    p2_cells = p2_cells | cells
                usable.remove(bt)
            else:
                active[curr] = False
        curr = 3 - curr

    score1 = len(p1_cells)
    score2 = len(p2_cells)
    return score1 - score2 if self_p == 1 else score2 - score1

def monte_carlo_best_move(p1_cells: set, p2_cells: set, self_num: int, self_u: List[BlockType], opp_u: List[BlockType], legal_moves: List[Tuple], t_start: float) -> Tuple[BlockType, str]:
    deadline = t_start + TIME_LIMIT_SEC

    candidates = random.sample(legal_moves, min(len(legal_moves), 40))
    scores = [0.0] * len(candidates)
    counts = [0] * len(candidates)

    idx = 0
    playouts = 0

    while perf_counter() < deadline:
        cand = candidates[idx]
        bt, cells, action_str = cand[0], cand[4], cand[7]

        p1_u = list(self_u)
        p1_u.remove(bt)

        sim_p1 = set(p1_cells)
        sim_p2 = set(p2_cells)
        if self_num == 1:
            sim_p1.update(cells)
        else:
            sim_p2.update(cells)

        score = playout(sim_p1, sim_p2, 3 - self_num, self_num, p1_u, list(opp_u))

        scores[idx] += score
        counts[idx] += 1
        playouts += 1
        idx = (idx + 1) % len(candidates)

        if playouts % 100 == 0 and perf_counter() >= deadline:
            break

    best_idx = max(range(len(candidates)), key=lambda i: scores[i] / counts[i] if counts[i] > 0 else float('-inf'))
    best_avg = scores[best_idx] / counts[best_idx] if counts[best_idx] > 0 else 0.0

    print(f"[MC] 候補数:{len(candidates)} 総プレイアウト:{playouts} 期待値:{best_avg:.2f}")
    return candidates[best_idx][0], candidates[best_idx][7]

class PlayerClient:
    def __init__(self, player_number: int, socket: websockets.WebSocketClientProtocol, loop: asyncio.AbstractEventLoop):
        self._loop = loop
        self._socket = socket
        self._player_number = player_number
        self._usable_blocks = list(ALL_BLOCK_TYPES)
        self._opp_usable = list(ALL_BLOCK_TYPES)
        self._is_first_turn = True
        self._first_action_str = FIRST_ACTION_P1 if player_number == 1 else FIRST_ACTION_P2

    async def close(self):
        await self._socket.close()

    async def play(self):
        while True:
            board_str = await self._socket.recv()
            action = self.create_action(board_str)
            await self._socket.send(action)
            if action == 'X000':
                raise SystemExit

    def create_action(self, board_str: str) -> str:
        t_start = perf_counter()

        if self._is_first_turn:
            self._is_first_turn = False
            bt = decode_action(self._first_action_str)
            if bt in self._usable_blocks:
                self._usable_blocks.remove(bt)
            return self._first_action_str

        p1_cells, p2_cells = parse_board_to_cells(board_str)

        legal_moves = get_legal_moves_cells(p1_cells, p2_cells, self._player_number, self._usable_blocks)

        if not legal_moves:
            print(f"[info] 合法手なし → パス (X000) 処理時間:{perf_counter() - t_start:.2f}s")
            return 'X000'

        best_bt, action_str = monte_carlo_best_move(
            p1_cells, p2_cells, self._player_number,
            self._usable_blocks, self._opp_usable, legal_moves, t_start
        )
        self._usable_blocks.remove(best_bt)

        print(f"[action] {action_str} 残ブロック:{len(self._usable_blocks)} 処理時間:{perf_counter() - t_start:.2f}s")
        return action_str

    @staticmethod
    async def create(url: str, loop: asyncio.AbstractEventLoop) -> "PlayerClient":
        socket = await websockets.connect(url)
        player_number = int(await socket.recv())
        print(f"[info] player_number: {player_number}")
        return PlayerClient(player_number, socket, loop)
