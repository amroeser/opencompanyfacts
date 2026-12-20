from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.saved_search_in_kind import SavedSearchInKind
from ..types import UNSET, Unset
from typing import cast
from typing import Union

if TYPE_CHECKING:
  from ..models.saved_search_in_params import SavedSearchInParams





T = TypeVar("T", bound="SavedSearchIn")



@_attrs_define
class SavedSearchIn:
    """ 
        Attributes:
            name (str):
            kind (Union[Unset, SavedSearchInKind]):  Default: SavedSearchInKind.PASSAGES.
            params (Union[Unset, SavedSearchInParams]):
     """

    name: str
    kind: Union[Unset, SavedSearchInKind] = SavedSearchInKind.PASSAGES
    params: Union[Unset, 'SavedSearchInParams'] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.saved_search_in_params import SavedSearchInParams
        name = self.name

        kind: Union[Unset, str] = UNSET
        if not isinstance(self.kind, Unset):
            kind = self.kind.value


        params: Union[Unset, dict[str, Any]] = UNSET
        if not isinstance(self.params, Unset):
            params = self.params.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "name": name,
        })
        if kind is not UNSET:
            field_dict["kind"] = kind
        if params is not UNSET:
            field_dict["params"] = params

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.saved_search_in_params import SavedSearchInParams
        d = dict(src_dict)
        name = d.pop("name")

        _kind = d.pop("kind", UNSET)
        kind: Union[Unset, SavedSearchInKind]
        if isinstance(_kind,  Unset):
            kind = UNSET
        else:
            kind = SavedSearchInKind(_kind)




        _params = d.pop("params", UNSET)
        params: Union[Unset, SavedSearchInParams]
        if isinstance(_params,  Unset):
            params = UNSET
        else:
            params = SavedSearchInParams.from_dict(_params)




        saved_search_in = cls(
            name=name,
            kind=kind,
            params=params,
        )


        saved_search_in.additional_properties = d
        return saved_search_in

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
