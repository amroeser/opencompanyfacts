from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.chunk_out import ChunkOut





T = TypeVar("T", bound="ChunkContext")



@_attrs_define
class ChunkContext:
    """ 
        Attributes:
            chunk (ChunkOut):
            previous (list['ChunkOut']):
            next_ (list['ChunkOut']):
     """

    chunk: 'ChunkOut'
    previous: list['ChunkOut']
    next_: list['ChunkOut']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.chunk_out import ChunkOut
        chunk = self.chunk.to_dict()

        previous = []
        for previous_item_data in self.previous:
            previous_item = previous_item_data.to_dict()
            previous.append(previous_item)



        next_ = []
        for next_item_data in self.next_:
            next_item = next_item_data.to_dict()
            next_.append(next_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "chunk": chunk,
            "previous": previous,
            "next": next_,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.chunk_out import ChunkOut
        d = dict(src_dict)
        chunk = ChunkOut.from_dict(d.pop("chunk"))




        previous = []
        _previous = d.pop("previous")
        for previous_item_data in (_previous):
            previous_item = ChunkOut.from_dict(previous_item_data)



            previous.append(previous_item)


        next_ = []
        _next_ = d.pop("next")
        for next_item_data in (_next_):
            next_item = ChunkOut.from_dict(next_item_data)



            next_.append(next_item)


        chunk_context = cls(
            chunk=chunk,
            previous=previous,
            next_=next_,
        )


        chunk_context.additional_properties = d
        return chunk_context

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
