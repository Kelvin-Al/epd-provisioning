"""Generate an isolated, source-guarded InternVL metadata-adapter proposal.

Reads the selected SIF source snapshot; never installs, imports a model,
executes remote code, contacts a host, or opens an existing output for writing.
"""
import argparse
import ast
import hashlib
from pathlib import Path
import stat

PARENT_SHA='32aca0116ece9f898fbaec139872b5ea469e8099f7d6d215f6ac7d269ad63631'

PARSER=r'''
class InternVLPlaceholderDataParser(MultiModalDataParser):
    """Image-only EC dictionary schema; values optional only on an EC consumer."""
    embedding_fields = {
        "image": {"image_embeds": "values", "image_num_patches": "metadata"},
    }

    def __init__(self, *, tokens_per_tile, valid_tile_counts, **kwargs):
        super().__init__(**kwargs)
        self.tokens_per_tile = tokens_per_tile
        self.valid_tile_counts = frozenset(valid_tile_counts)

    def _parse_image_data(self, data):
        if not isinstance(data, dict):
            return super()._parse_image_data(data)
        if set(data) - {"image_embeds", "image_num_patches"}:
            raise ValueError("Unknown InternVL embedding dictionary field")
        counts = data.get("image_num_patches")
        if (not isinstance(counts, torch.Tensor)
                or counts.dtype not in (torch.int32, torch.int64)
                or counts.ndim not in (1, 2)
                or counts.ndim == 2 and counts.shape[1] != 1):
            raise ValueError("image_num_patches must contain integer tile counts")
        counts = counts.flatten()
        values = counts.tolist()
        if not values or any(type(n) is not int or n not in self.valid_tile_counts for n in values):
            raise ValueError("Invalid or unreachable InternVL tile count")
        if "image_embeds" in data:
            embeddings = data["image_embeds"]
            if len(embeddings) != len(values) or any(
                embedding.ndim != 2 or embedding.shape[0] != count*self.tokens_per_tile
                or embedding.shape[1] != self.expected_hidden_size
                for embedding, count in zip(embeddings, values)
            ):
                raise ValueError("image_num_patches does not match image_embeds")
        required, optional = self.embedding_field_sets("image")
        return DictEmbeddingItems(
            {**data, "image_num_patches": counts}, modality="image",
            required_fields=required, optional_fields=optional,
            fields_factory=lambda _: {
                "image_embeds": MultiModalFieldConfig.batched("image"),
                "image_num_patches": MultiModalFieldConfig.batched("image", keep_on_cpu=True),
            },
        )


'''

GET_PARSER=r'''
    def get_data_parser(self) -> MultiModalDataParser:
        processor = self.get_hf_processor()
        image_processor = processor.image_processor
        if (image_processor.image_size != 448
                or image_processor.min_dynamic_patch != 1
                or image_processor.max_dynamic_patch != 12
                or image_processor.dynamic_image_size is not True
                or image_processor.use_thumbnail is not True
                or processor.image_seq_length != 256):
            raise ValueError("Proposal only covers pinned default InternVL 8B tile policy")
        return InternVLPlaceholderDataParser(
            expected_hidden_size=self._get_expected_hidden_size(),
            allow_missing_mm_embeddings=self.allow_missing_mm_embeddings,
            tokens_per_tile=processor.image_seq_length,
            valid_tile_counts=(1, *range(3, 14)),
        )

'''


def replace_once(text,old,new):
    if text.count(old)!=1:raise ValueError('qualified_source_context_changed')
    return text.replace(old,new,1)


def patched(raw):
    if hashlib.sha256(raw).hexdigest()!=PARENT_SHA:raise ValueError('actual_SIF_InternVL_source_SHA_changed')
    text=raw.decode()
    text=replace_once(text,'from vllm.multimodal.parse import (\n',
        'from vllm.multimodal.parse import (\n    DictEmbeddingItems,\n    MultiModalDataParser,\n')
    marker='class BaseInternVLProcessingInfo(BaseProcessingInfo):\n'
    text=replace_once(text,marker,PARSER+marker)
    marker='    def get_supported_mm_limits(self) -> Mapping[str, int | None]:\n'
    text=replace_once(text,marker,GET_PARSER+marker)
    text=replace_once(text,'"image", (ImageEmbeddingItems, ImageProcessorItems)\n',
        '"image", (ImageEmbeddingItems, ImageProcessorItems, DictEmbeddingItems)\n')
    marker='            if isinstance(images, ImageEmbeddingItems):\n'
    text=replace_once(text,marker,
        '            if isinstance(images, DictEmbeddingItems):\n'
        '                feature_size = image_num_patches[item_idx] * hf_processor.image_seq_length\n'
        '            elif isinstance(images, ImageEmbeddingItems):\n')
    ast.parse(text)
    return text.encode()


def main():
    parser=argparse.ArgumentParser(__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    allowed=Path(__file__).resolve().parent/'generated'
    if not args.output.resolve().is_relative_to(allowed.resolve()):raise ValueError('output_must_stay_in_isolated_proposal_generated_tree')
    for path in (args.source,args.output):
        for component in (*path.absolute().parents,path.absolute()):
            try:info=component.lstat()
            except FileNotFoundError:continue
            if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0x400):raise ValueError('aliased_source_or_output_component')
    if args.output.exists():raise ValueError('regular_source_fresh_output_required')
    if args.output.resolve()==args.source.resolve():raise ValueError('source_is_read_only')
    data=patched(args.source.read_bytes())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('xb') as stream:stream.write(data)
    print(hashlib.sha256(data).hexdigest())


if __name__=='__main__':main()
