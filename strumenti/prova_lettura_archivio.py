"""Una cartella non leggibile non è una cartella vuota. Nessuno scanner richiesto."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from dove import PROG


class LetturaArchivio(unittest.TestCase):
    def test_numero_solo_dopo_una_lettura_riuscita(self):
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for f in Path(PROG).glob('*.py'):
            shutil.copyfile(f, tmp / f.name)
        sys.path.insert(0, str(tmp))
        self.addCleanup(sys.path.remove, str(tmp))
        import core
        import iptc
        import server

        self.assertTrue(Path(core.OUT).is_relative_to(tmp))
        hub = server.HUB
        hub.boxes = [{'on': True, 'rect': ((100, 100), (160, 120), 0.0)}]
        self.assertEqual(server.folder_stats(), (0, 0))
        nome = 'CS_0001'
        foto = Path(core.DIR_PRONTE, nome + '.png')
        Image.new('L', (160, 120)).save(foto)
        core.nomi_set({nome: 'Mare'})
        iptc.salva([nome], {'title': 'Porto'})
        hub.state.update(counter=7, last_front=[{'name': nome, 'w_mm': 120}])
        hub.preview = b'preview'
        drop = tmp / 'import.png'
        shutil.copyfile(foto, drop)
        hub.source = (str(drop), 300)
        hub.pending_scan = True

        with patch.object(server.os, 'listdir', side_effect=PermissionError), patch.object(server, 'save_state') as save:
            hub.on_worker('idle', {})
            self.assertTrue(hub.worker.jobs.empty())
            self.assertFalse(hub.busy)
            self.assertTrue(hub.reviewed)
            self.assertTrue(hub.waiting_for_folder)
            self.assertEqual(hub.status_kind, 'err')
            self.assertIsNone(server.back_to_front('back_no_front_001'))
            save.assert_not_called()
        self.assertEqual(hub.state['counter'], 7)
        self.assertEqual(hub.state['last_front'], [{'name': nome, 'w_mm': 120}])
        self.assertEqual(core.nomi_load()[nome], 'Mare')
        self.assertEqual(iptc.di(nome)['title'], 'Porto')

        # Sei intervalli a riposo bastano per archiviare un file senza foto.
        # Una foto in attesa di riprovare deve invece rimanere in coda.
        hub.waiting_for_folder = False
        with (
            patch.object(server, 'DROPS', [str(drop)]),
            patch.object(core, 'pending_drops', return_value=[]),
            patch.object(server, 'folder_stats', side_effect=PermissionError),
            patch.object(hub, 'cmd_preview', side_effect=lambda auto, path: hub.cmd_scan()) as preview,
            patch.object(shutil, 'move') as move,
            patch.object(server.time, 'sleep', side_effect=[None] * 8 + [StopIteration]),
        ):
            with self.assertRaises(StopIteration):
                server.drops_runner()
            preview.assert_called_once_with(auto=True, path=str(drop))
            move.assert_not_called()
        hub.cmd_auto()
        azione, dati = hub.worker.jobs.get_nowait()
        self.assertFalse(hub.waiting_for_folder)
        self.assertEqual(dati['source'], str(drop))
        self.assertEqual((azione, dati['names']), ('scan', ['CS_0002']))


if __name__ == '__main__':
    unittest.main(verbosity=2)
