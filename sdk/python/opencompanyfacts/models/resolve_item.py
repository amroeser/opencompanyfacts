from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.resolve_item_id_type import ResolveItemIdType
from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="ResolveItem")



@_attrs_define
class ResolveItem:
    """ 
        Attributes:
            value (str):
            id_type (Union[Unset, ResolveItemIdType]):  Default: ResolveItemIdType.AUTO.
            mic (Union[None, Unset, str]): optional exchange MIC to narrow a ticker
     """

    value: str
    id_type: Union[Unset, ResolveItemIdType] = ResolveItemIdType.AUTO
    mic: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        value = self.value

        id_type: Union[Unset, str] = UNSET
        if not isinstance(self.id_type, Unset):
            id_type = self.id_type.value


        mic: Union[None, Unset, str]
        if isinstance(self.mic, Unset):
            mic = UNSET
        else:
            mic = self.mic


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "value": value,
        })
        if id_type is not UNSET:
            field_dict["id_type"] = id_type
        if mic is not UNSET:
            field_dict["mic"] = mic

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        value = d.pop("value")

        _id_type = d.pop("id_type", UNSET)
        id_type: Union[Unset, ResolveItemIdType]
        if isinstance(_id_type,  Unset):
            id_type = UNSET
        else:
            id_type = ResolveItemIdType(_id_type)




        def _parse_mic(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        mic = _parse_mic(d.pop("mic", UNSET))


        resolve_item = cls(
            value=value,
            id_type=id_type,
            mic=mic,
        )


        resolve_item.additional_properties = d
        return resolve_item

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
