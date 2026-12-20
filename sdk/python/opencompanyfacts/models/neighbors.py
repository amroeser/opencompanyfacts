from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.neighbor_ref import NeighborRef





T = TypeVar("T", bound="Neighbors")



@_attrs_define
class Neighbors:
    """ 
        Attributes:
            previous (Union['NeighborRef', None]):
            next_ (Union['NeighborRef', None]):
     """

    previous: Union['NeighborRef', None]
    next_: Union['NeighborRef', None]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.neighbor_ref import NeighborRef
        previous: Union[None, dict[str, Any]]
        if isinstance(self.previous, NeighborRef):
            previous = self.previous.to_dict()
        else:
            previous = self.previous

        next_: Union[None, dict[str, Any]]
        if isinstance(self.next_, NeighborRef):
            next_ = self.next_.to_dict()
        else:
            next_ = self.next_


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "previous": previous,
            "next": next_,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.neighbor_ref import NeighborRef
        d = dict(src_dict)
        def _parse_previous(data: object) -> Union['NeighborRef', None]:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                previous_type_0 = NeighborRef.from_dict(data)



                return previous_type_0
            except: # noqa: E722
                pass
            return cast(Union['NeighborRef', None], data)

        previous = _parse_previous(d.pop("previous"))


        def _parse_next_(data: object) -> Union['NeighborRef', None]:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                next_type_0 = NeighborRef.from_dict(data)



                return next_type_0
            except: # noqa: E722
                pass
            return cast(Union['NeighborRef', None], data)

        next_ = _parse_next_(d.pop("next"))


        neighbors = cls(
            previous=previous,
            next_=next_,
        )


        neighbors.additional_properties = d
        return neighbors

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
