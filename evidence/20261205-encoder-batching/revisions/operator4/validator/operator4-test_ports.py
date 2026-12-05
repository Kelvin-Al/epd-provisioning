"""CPU/socket fixtures for port isolation. No model, scheduler or external host."""
import ast
import importlib.util
from pathlib import Path
import socket
import sys
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('operator4_controller', HERE/'controller.py')
controller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(controller)


class FakeSocket:
    def __init__(self, fail=False):
        self.operations = []
        self.closed = False
        self.fail = fail
    def setsockopt(self, level, name, value):
        self.operations.append(('option', level, name, value))
    def bind(self, address):
        self.operations.append(('bind', address))
        if self.fail:
            raise OSError(98, 'synthetic address already in use')
    def close(self):
        self.closed = True


class PortTests(unittest.TestCase):
    def test_six_blocks_disjoint_below_ephemeral(self):
        seen = set()
        for residue in range(150):
            for index in range(6):
                base = controller.deployment_base_port(150+residue, index)
                ports = set(range(base, base+5))
                self.assertFalse(seen & ports)
                self.assertTrue(20000 <= min(ports) and max(ports) < 32768)
                seen.update(ports)
        self.assertEqual(len(seen), 4500)

    def test_known_job_namespace(self):
        self.assertEqual([controller.deployment_base_port(854266, i) for i in range(6)],
                         [20960, 20968, 20976, 20984, 20992, 21000])

    def test_invalid_inputs_rejected(self):
        for job, index in ((0, 0), (-1, 0), (True, 0), (1, -1), (1, 6), (1, True)):
            with self.assertRaises(ValueError):
                controller.deployment_base_port(job, index)
        for base in (80, 32764, True, -1):
            with self.assertRaises(ValueError):
                controller.probe_deployment_ports(base)

    def test_reuseaddr_before_bind_no_reuseport_and_all_closed(self):
        sockets = []
        def factory(*args):
            self.assertEqual(args, (socket.AF_INET, socket.SOCK_STREAM))
            sock = FakeSocket()
            sockets.append(sock)
            return sock
        controller.probe_deployment_ports(25000, factory)
        self.assertEqual(len(sockets), 5)
        for index, sock in enumerate(sockets):
            self.assertEqual(sock.operations, [('option', socket.SOL_SOCKET, socket.SO_REUSEADDR, 1),
                                               ('bind', ('127.0.0.1', 25000+index))])
            self.assertTrue(sock.closed)

    def test_bind_failure_closes_previously_bound_and_failed_socket(self):
        sockets = []
        def factory(*_):
            sock = FakeSocket(fail=len(sockets) == 2)
            sockets.append(sock)
            return sock
        with self.assertRaises(OSError):
            controller.probe_deployment_ports(25000, factory)
        self.assertEqual(len(sockets), 3)
        self.assertTrue(all(sock.closed for sock in sockets))

    def test_only_port_block_of_original_main_changed(self):
        parent = HERE.parents[1]/'execution/controller.py'
        original = ast.parse(parent.read_text())
        revised = ast.parse((HERE/'controller.py').read_text())
        old_main = next(node for node in original.body if isinstance(node, ast.FunctionDef) and node.name == 'main')
        new_main = next(node for node in revised.body if isinstance(node, ast.FunctionDef) and node.name == 'main')
        def prune(node):
            class Prune(ast.NodeTransformer):
                def visit_Assign(self, item):
                    if any(isinstance(target, ast.Name) and target.id in ('base_port', 'probes') for target in item.targets):
                        return None
                    return self.generic_visit(item)
                def visit_Try(self, item):
                    if item.body and isinstance(item.body[0], ast.For) and isinstance(item.body[0].target, ast.Name) and item.body[0].target.id == 'port':
                        return None
                    return self.generic_visit(item)
                def visit_Expr(self, item):
                    if isinstance(item.value, ast.Call) and isinstance(item.value.func, ast.Name) and item.value.func.id == 'probe_deployment_ports':
                        return None
                    return self.generic_visit(item)
            return Prune().visit(node)
        self.assertEqual(ast.dump(prune(old_main), include_attributes=False),
                         ast.dump(prune(new_main), include_attributes=False))

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux SO_REUSEADDR/listener semantics; run on a task-owned login fixture')
    def test_linux_live_listener_is_rejected(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            # Helper range restriction is intentionally independent of this
            # ephemeral test socket. Exercise its exact bind options directly.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                with self.assertRaises(OSError):
                    probe.bind(listener.getsockname())

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux TIME_WAIT semantics; not established by Windows mocks')
    def test_linux_reuseaddr_allows_own_time_wait(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            address = listener.getsockname()
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as client:
                client.connect(address)
                connection, _ = listener.accept()
                connection.close()  # Server side actively closes this connection.
                self.assertEqual(client.recv(1), b'')
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(address)


if __name__ == '__main__':
    unittest.main()
