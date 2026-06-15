import asyncio
import random
from dataclasses import dataclass
from time import perf_counter
from typing import Dict, FrozenSet, List, Optional, Set, Tuple

import websockets

from blocks_duo.Block import Block
from blocks_duo.BlockRotation import BlockRotation
from blocks_duo.BlockType import BlockType

FIRST_ACTION_P1 = 'R055'
FIRST_ACTION_P2 = 'R488'
TIME_LIMIT_SEC = 8.5
BOARD_SIZE = 14
ROW_IDS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', 'A', 'B', 'C', 'D', 'E']
ALL_BLOCK_TYPES = [block_type for block_type in BlockType if block_type != BlockType.X]

@dataclass(frozen=True)
class Move:

    block_type: BlockType
    rotation: int
    x: int
    y: int
    cells: FrozenSet[Tuple[int, int]]
    edges: FrozenSet[Tuple[int, int]]
    corners: FrozenSet[Tuple[int, int]]
    action_str: str

MoveCache = Dict[BlockType, List[Move]]

def get_cell_sets(
    block_map,
    px: int,
    py: int,
) -> Tuple[
    FrozenSet[Tuple[int, int]],
    FrozenSet[Tuple[int, int]],
    FrozenSet[Tuple[int, int]],
]:

    cells = set()
    block_height = len(block_map)
    block_width = len(block_map[0])

    for y in range(block_height):
        for x in range(block_width):
            if block_map[y][x]:
                board_x = px + x
                board_y = py + y
                cells.add((board_x, board_y))

    edges = set()
    corners = set()

    for cell_x, cell_y in cells:
        for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            next_x = cell_x + dx
            next_y = cell_y + dy

            if 0 <= next_x < BOARD_SIZE and 0 <= next_y < BOARD_SIZE:
                edges.add((next_x, next_y))

        for dx, dy in [(-1, -1), (-1, 1), (1, -1), (1, 1)]:
            next_x = cell_x + dx
            next_y = cell_y + dy

            if 0 <= next_x < BOARD_SIZE and 0 <= next_y < BOARD_SIZE:
                corners.add((next_x, next_y))

    edges -= cells
    corners -= cells

    corners -= edges

    return frozenset(cells), frozenset(edges), frozenset(corners)

def build_move_cache() -> MoveCache:

    print("[info] 起動時キャッシュ構築開始（数秒かかります）...")

    move_cache = {}

    for block_type in ALL_BLOCK_TYPES:
        move_cache[block_type] = []
        seen_shapes = set()

        if block_type == BlockType.R:
            rotation_values = range(8)
        else:
            rotation_values = range(4)

        for rotation_value in rotation_values:
            try:
                block = Block(block_type, BlockRotation(rotation_value))
            except Exception:
                continue

            block_shape = tuple(tuple(row) for row in block.block_map)
            if block_shape in seen_shapes:
                continue
            seen_shapes.add(block_shape)

            block_height = block.shape_y
            block_width = block.shape_x

            max_y = BOARD_SIZE - block_height + 1
            max_x = BOARD_SIZE - block_width + 1

            for py in range(max_y):
                for px in range(max_x):
                    cells, edges, corners = get_cell_sets(block.block_map, px, py)
                    action_str = f"{block_type.value}{rotation_value}{ROW_IDS[px]}{ROW_IDS[py]}"

                    move = Move(
                        block_type=block_type,
                        rotation=rotation_value,
                        x=px,
                        y=py,
                        cells=cells,
                        edges=edges,
                        corners=corners,
                        action_str=action_str,
                    )
                    move_cache[block_type].append(move)

    print("[info] キャッシュ構築完了。")
    return move_cache

MOVE_CACHE = build_move_cache()

def parse_board_to_cells(board_str: str) -> Tuple[Set[Tuple[int, int]], Set[Tuple[int, int]]]:

    p1_cells = set()
    p2_cells = set()

    board_lines = board_str.strip().split('\n')

    for y, line in enumerate(board_lines[1:]):
        for x, char in enumerate(line[1:]):
            if char == 'o':
                p1_cells.add((x, y))
            elif char == 'x':
                p2_cells.add((x, y))

    return p1_cells, p2_cells

def decode_action(action_str: str) -> BlockType:

    block_char = action_str[0]
    return BlockType(block_char)

def get_my_cells(
    p1_cells: Set[Tuple[int, int]],
    p2_cells: Set[Tuple[int, int]],
    player_number: int,
) -> Set[Tuple[int, int]]:

    if player_number == 1:
        return p1_cells
    else:
        return p2_cells

def can_place_move(
    move: Move,
    occupied_cells: Set[Tuple[int, int]],
    my_cells: Set[Tuple[int, int]],
) -> bool:

    does_not_overlap = move.cells.isdisjoint(occupied_cells)

    does_not_touch_my_edge = move.edges.isdisjoint(my_cells)

    touches_my_corner = not move.corners.isdisjoint(my_cells)

    if does_not_overlap and does_not_touch_my_edge and touches_my_corner:
        return True
    else:
        return False

def get_legal_moves_cells(
    p1_cells: Set[Tuple[int, int]],
    p2_cells: Set[Tuple[int, int]],
    player_number: int,
    usable_blocks: List[BlockType],
) -> List[Move]:

    legal_moves = []

    occupied_cells = p1_cells | p2_cells

    my_cells = get_my_cells(p1_cells, p2_cells, player_number)

    for block_type in usable_blocks:
        for move in MOVE_CACHE[block_type]:
            if can_place_move(move, occupied_cells, my_cells):
                legal_moves.append(move)

    return legal_moves

def sample_move_fast(
    p1_cells: Set[Tuple[int, int]],
    p2_cells: Set[Tuple[int, int]],
    player_number: int,
    usable_blocks: List[BlockType],
) -> Optional[Move]:

    occupied_cells = p1_cells | p2_cells
    my_cells = get_my_cells(p1_cells, p2_cells, player_number)

    candidate_blocks = list(usable_blocks)
    random.shuffle(candidate_blocks)

    for block_type in candidate_blocks:
        moves = MOVE_CACHE[block_type]

        if not moves:
            continue

        start_index = random.randint(0, len(moves) - 1)

        for i in range(len(moves)):
            move_index = (start_index + i) % len(moves)
            move = moves[move_index]

            if can_place_move(move, occupied_cells, my_cells):
                return move

    return None

def get_usable_blocks_for_player(
    current_player: int,
    p1_usable_blocks: List[BlockType],
    p2_usable_blocks: List[BlockType],
) -> List[BlockType]:

    if current_player == 1:
        return p1_usable_blocks
    else:
        return p2_usable_blocks

def add_move_to_board(
    p1_cells: Set[Tuple[int, int]],
    p2_cells: Set[Tuple[int, int]],
    current_player: int,
    move: Move,
) -> Tuple[Set[Tuple[int, int]], Set[Tuple[int, int]]]:

    if current_player == 1:
        p1_cells = p1_cells | move.cells
    else:
        p2_cells = p2_cells | move.cells

    return p1_cells, p2_cells

def calculate_score_diff(
    p1_cells: Set[Tuple[int, int]],
    p2_cells: Set[Tuple[int, int]],
    self_player_number: int,
) -> int:

    score1 = len(p1_cells)
    score2 = len(p2_cells)

    if self_player_number == 1:
        return score1 - score2
    else:
        return score2 - score1

def simulate_until_game_end(
    p1_cells: Set[Tuple[int, int]],
    p2_cells: Set[Tuple[int, int]],
    current_player: int,
    self_player_number: int,
    p1_usable_blocks: List[BlockType],
    p2_usable_blocks: List[BlockType],
) -> int:

    player1_can_move = True
    player2_can_move = True

    while player1_can_move or player2_can_move:
        if current_player == 1:
            current_player_can_move = player1_can_move
        else:
            current_player_can_move = player2_can_move

        if current_player_can_move:
            usable_blocks = get_usable_blocks_for_player(
                current_player,
                p1_usable_blocks,
                p2_usable_blocks,
            )

            move = sample_move_fast(
                p1_cells,
                p2_cells,
                current_player,
                usable_blocks,
            )

            if move:
                p1_cells, p2_cells = add_move_to_board(
                    p1_cells,
                    p2_cells,
                    current_player,
                    move,
                )
                usable_blocks.remove(move.block_type)
            else:
                if current_player == 1:
                    player1_can_move = False
                else:
                    player2_can_move = False

        current_player = 3 - current_player

    return calculate_score_diff(p1_cells, p2_cells, self_player_number)

def create_initial_simulation_state(
    p1_cells: Set[Tuple[int, int]],
    p2_cells: Set[Tuple[int, int]],
    self_player_number: int,
    self_usable_blocks: List[BlockType],
    opponent_usable_blocks: List[BlockType],
    first_move: Move,
) -> Tuple[
    Set[Tuple[int, int]],
    Set[Tuple[int, int]],
    List[BlockType],
    List[BlockType],
]:

    simulated_p1_cells = set(p1_cells)
    simulated_p2_cells = set(p2_cells)

    if self_player_number == 1:
        simulated_p1_cells.update(first_move.cells)

        p1_usable_blocks = list(self_usable_blocks)
        p1_usable_blocks.remove(first_move.block_type)

        p2_usable_blocks = list(opponent_usable_blocks)
    else:
        simulated_p2_cells.update(first_move.cells)

        p1_usable_blocks = list(opponent_usable_blocks)

        p2_usable_blocks = list(self_usable_blocks)
        p2_usable_blocks.remove(first_move.block_type)

    return simulated_p1_cells, simulated_p2_cells, p1_usable_blocks, p2_usable_blocks

def find_best_candidate_index(
    scores: List[float],
    counts: List[int],
) -> Tuple[int, float]:

    best_index = 0
    best_average_score = float('-inf')

    for i in range(len(scores)):
        if counts[i] <= 0:
            continue

        average_score = scores[i] / counts[i]

        if average_score > best_average_score:
            best_average_score = average_score
            best_index = i

    if best_average_score == float('-inf'):
        best_average_score = 0.0

    return best_index, best_average_score

def monte_carlo_best_move(
    p1_cells: Set[Tuple[int, int]],
    p2_cells: Set[Tuple[int, int]],
    self_player_number: int,
    self_usable_blocks: List[BlockType],
    opponent_usable_blocks: List[BlockType],
    legal_moves: List[Move],
    start_time: float,
) -> Tuple[BlockType, str]:

    deadline = start_time + TIME_LIMIT_SEC

    candidate_count = min(len(legal_moves), 40)
    candidates = random.sample(legal_moves, candidate_count)

    scores = [0.0] * len(candidates)
    counts = [0] * len(candidates)

    candidate_index = 0
    playout_count = 0

    while perf_counter() < deadline:
        candidate_move = candidates[candidate_index]

        (
            simulated_p1_cells,
            simulated_p2_cells,
            p1_usable_blocks,
            p2_usable_blocks,
        ) = create_initial_simulation_state(
            p1_cells,
            p2_cells,
            self_player_number,
            self_usable_blocks,
            opponent_usable_blocks,
            candidate_move,
        )

        score = simulate_until_game_end(
            simulated_p1_cells,
            simulated_p2_cells,
            3 - self_player_number,
            self_player_number,
            p1_usable_blocks,
            p2_usable_blocks,
        )

        scores[candidate_index] += score
        counts[candidate_index] += 1
        playout_count += 1

        candidate_index += 1
        if candidate_index >= len(candidates):
            candidate_index = 0

        if playout_count % 100 == 0 and perf_counter() >= deadline:
            break

    best_index, best_average_score = find_best_candidate_index(scores, counts)
    best_move = candidates[best_index]

    print(
        f"[MC] 候補数:{len(candidates)} "
        f"総プレイアウト:{playout_count} "
        f"期待値:{best_average_score:.2f}"
    )

    return best_move.block_type, best_move.action_str

class PlayerClient:
    def __init__(
        self,
        player_number: int,
        socket: websockets.WebSocketClientProtocol,
        loop: asyncio.AbstractEventLoop,
    ):
        self._loop = loop
        self._socket = socket
        self._player_number = player_number

        self._usable_blocks = list(ALL_BLOCK_TYPES)

        self._opp_usable = list(ALL_BLOCK_TYPES)

        self._is_first_turn = True

        if player_number == 1:
            self._first_action_str = FIRST_ACTION_P1
        else:
            self._first_action_str = FIRST_ACTION_P2

        self._prev_p1_cells = set()
        self._prev_p2_cells = set()

    async def close(self):
        await self._socket.close()

    async def play(self):
        while True:
            board_str = await self._socket.recv()
            action = self.create_action(board_str)
            await self._socket.send(action)

            if action == 'X000':
                raise SystemExit

    def handle_first_turn(self) -> str:
        """初手だけ固定手を返す。"""

        self._is_first_turn = False

        first_block_type = decode_action(self._first_action_str)

        if first_block_type in self._usable_blocks:
            self._usable_blocks.remove(first_block_type)

        return self._first_action_str

    def get_opponent_added_cells(
        self,
        p1_cells: Set[Tuple[int, int]],
        p2_cells: Set[Tuple[int, int]],
    ) -> Set[Tuple[int, int]]:
        """前回盤面との差分から、相手が今回増やしたマスを返す。"""

        if self._player_number == 1:
            return p2_cells - self._prev_p2_cells
        else:
            return p1_cells - self._prev_p1_cells

    def remove_used_opponent_block(
        self,
        opponent_added_cells: Set[Tuple[int, int]],
    ):
        """相手が使ったブロックを推定して、相手の残りブロックから削除する。"""

        if not opponent_added_cells:
            return

        added_cells_frozen = frozenset(opponent_added_cells)

        for block_type in list(self._opp_usable):
            found_same_shape = False

            for move in MOVE_CACHE[block_type]:
                if move.cells == added_cells_frozen:
                    found_same_shape = True
                    break

            if found_same_shape:
                self._opp_usable.remove(block_type)
                break

    def update_previous_board(
        self,
        p1_cells: Set[Tuple[int, int]],
        p2_cells: Set[Tuple[int, int]],
    ):
        """次ターンの差分確認用に、現在の盤面を保存する。"""

        self._prev_p1_cells = set(p1_cells)
        self._prev_p2_cells = set(p2_cells)

    def create_action(self, board_str: str) -> str:
        start_time = perf_counter()

        if self._is_first_turn:
            return self.handle_first_turn()

        p1_cells, p2_cells = parse_board_to_cells(board_str)

        opponent_added_cells = self.get_opponent_added_cells(p1_cells, p2_cells)
        self.remove_used_opponent_block(opponent_added_cells)

        legal_moves = get_legal_moves_cells(
            p1_cells,
            p2_cells,
            self._player_number,
            self._usable_blocks,
        )

        self.update_previous_board(p1_cells, p2_cells)

        if not legal_moves:
            elapsed_time = perf_counter() - start_time
            print(f"[info] 合法手なし → パス (X000) 処理時間:{elapsed_time:.2f}s")
            return 'X000'

        best_block_type, action_str = monte_carlo_best_move(
            p1_cells,
            p2_cells,
            self._player_number,
            self._usable_blocks,
            self._opp_usable,
            legal_moves,
            start_time,
        )

        self._usable_blocks.remove(best_block_type)

        elapsed_time = perf_counter() - start_time
        print(
            f"[action] {action_str} "
            f"残ブロック:{len(self._usable_blocks)} "
            f"処理時間:{elapsed_time:.2f}s"
        )

        return action_str

    @staticmethod
    async def create(
        url: str,
        loop: asyncio.AbstractEventLoop,
    ) -> "PlayerClient":
        socket = await websockets.connect(url)
        player_number = int(await socket.recv())
        print(f"[info] player_number: {player_number}")
        return PlayerClient(player_number, socket, loop)
